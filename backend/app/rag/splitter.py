"""
法条切分器

根据民法典 .txt 文件的实际格式：
- 正文以"第X条"开头
- 条与条之间用空行分隔
- 正文中没有章节标题

切分策略：按"第X条"正则分割，每条作为一个独立 chunk
"""
import re
from dataclasses import dataclass
from typing import List
from pathlib import Path

from app.core.logging import get_logger

logger = get_logger("splitter")


@dataclass
class LawChunk:
    """法条切片"""
    article_number: str       # 如 "第一条", "第一千二百六十条"
    content: str              # 法条正文（含条号）
    law_name: str             # 法律名称，如 "中华人民共和国民法典"
    source_file: str          # 来源文件名
    chunk_index: int          # 在该法律中的序号（从0开始）

    @property
    def full_text(self) -> str:
        """用于 Embedding 的完整文本"""
        return f"《{self.law_name}》{self.content}"

    @property
    def metadata(self) -> dict:
        """存入向量数据库的元数据"""
        return {
            "article_number": self.article_number,
            "law_name": self.law_name,
            "source_file": self.source_file,
            "chunk_index": self.chunk_index,
        }


# 匹配 "第X条" 的正则（支持中文数字和阿拉伯数字）
ARTICLE_PATTERN = re.compile(
    r'(第[一二三四五六七八九十百千零\d]+条)'
)


def split_law_file(file_path: str) -> List[LawChunk]:
    """
    切分单个法律文件

    Args:
        file_path: .txt 文件路径

    Returns:
        List[LawChunk]
    """
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"文件不存在: {file_path}")

    content = path.read_text(encoding="utf-8")

    # 提取法律名称（第一行）
    first_line = content.split("\n")[0].strip()
    law_name = first_line if first_line else path.stem

    # 找到正文开始位置（第一个"第一条"）
    first_article_match = re.search(r'\n(第一条\s)', content)
    if not first_article_match:
        logger.warning("未找到'第一条'，尝试从头切分", file=file_path)
        body = content
    else:
        body = content[first_article_match.start():]

    # 按"第X条"切分
    chunks = _split_by_articles(body, law_name, path.name)

    logger.info(
        "法条切分完成",
        file=path.name,
        law_name=law_name,
        total_chunks=len(chunks),
    )

    return chunks


def _split_by_articles(text: str, law_name: str, source_file: str) -> List[LawChunk]:
    """按'第X条'切分文本"""
    # 找到所有"第X条"的位置
    matches = list(ARTICLE_PATTERN.finditer(text))

    if not matches:
        logger.warning("未找到任何法条标记")
        return []

    chunks = []
    for i, match in enumerate(matches):
        # 当前条的开始位置
        start = match.start()

        # 当前条的结束位置（下一条的开始，或文本末尾）
        if i + 1 < len(matches):
            end = matches[i + 1].start()
        else:
            end = len(text)

        # 提取内容并清理
        article_content = text[start:end].strip()

        # 去除多余空行
        article_content = re.sub(r'\n{3,}', '\n\n', article_content)

        if article_content:
            chunks.append(LawChunk(
                article_number=match.group(1),
                content=article_content,
                law_name=law_name,
                source_file=source_file,
                chunk_index=i,
            ))

    return chunks


def split_all_laws(data_dir: str) -> List[LawChunk]:
    """
    切分目录下所有 .txt 法律文件

    Args:
        data_dir: 法条文件目录

    Returns:
        所有法条的 LawChunk 列表
    """
    data_path = Path(data_dir)
    if not data_path.exists():
        raise FileNotFoundError(f"目录不存在: {data_dir}")

    all_chunks = []
    txt_files = list(data_path.glob("*.txt"))

    if not txt_files:
        logger.warning("目录下没有 .txt 文件", dir=data_dir)
        return []

    logger.info("开始切分法条文件", dir=data_dir, file_count=len(txt_files))

    for file_path in sorted(txt_files):
        try:
            chunks = split_law_file(str(file_path))
            all_chunks.extend(chunks)
        except Exception as e:
            logger.error("切分文件失败", file=file_path.name, error=str(e))

    logger.info("全部切分完成", total_chunks=len(all_chunks), file_count=len(txt_files))
    return all_chunks
