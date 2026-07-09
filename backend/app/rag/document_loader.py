"""
法条文档加载器

支持中国法律文本的智能解析：
- 按"第X条"切分
- 保留层级结构（编 > 分编 > 章 > 节 > 条）
- 生成元数据（法律名称、编章节、条号）
"""
import re
import os
from pathlib import Path
from typing import List, Optional
from dataclasses import dataclass, field
from app.core.logging import get_logger

logger = get_logger("splitter")

@dataclass
class LawArticle:
    """法条数据结构"""
    law_name: str  # 法律名称
    article_number: str  # 条号，如 "第一百二十条"
    article_number_int: int  # 数字条号，如 120
    content: str  # 条文内容
    book: str = ""  # 编
    sub_book: str = ""  # 分编
    chapter: str = ""  # 章
    section: str = ""  # 节
    full_path: str = ""  # 完整路径：民法典 > 合同编 > 通则 > 一般规定 > 第464条
    metadata: dict = field(default_factory=dict)


class LawDocumentLoader:
    """法律文档加载器"""

    def __init__(self, laws_dir: str = "data/laws"):
        self.laws_dir = Path(laws_dir)

    def load_all(self) -> List[LawArticle]:
        """加载目录下所有法律文档"""
        all_articles = []

        for txt_file in self.laws_dir.glob("*.txt"):
            articles = self.load_file(txt_file)
            all_articles.extend(articles)
            print(f"  ✓ {txt_file.name}: {len(articles)} 条")

        print(f"总计加载{len(all_articles)}条法条")
        return all_articles

    def load_file(self, file_path: Path) -> List[LawArticle]:
        """加载单个法律文件"""
        law_name = file_path.stem  # 文件名作为法律名称

        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()

        return self._parse_law_text(content, law_name)

    def _parse_law_text(self, text: str, law_name: str) -> List[LawArticle]:
        """解析法律文本，按条文切分"""
        articles = []

        # 当前层级追踪
        current_book = ""  # 编
        current_sub_book = ""  # 分编
        current_chapter = ""  # 章
        current_section = ""  # 节

        # 正则模式
        book_pattern = re.compile(r'^第[一二三四五六七八九十]+编\s+(.+)$')
        sub_book_pattern = re.compile(r'^第[一二三四五六七八九十]+分编\s+(.+)$')
        chapter_pattern = re.compile(r'^第[一二三四五六七八九十百]+章\s+(.+)$')
        section_pattern = re.compile(r'^第[一二三四五六七八九十]+节\s+(.+)$')
        article_pattern = re.compile(
            r'^(第[一二三四五六七八九十百千零○〇]+条)\s+(.+?)(?=第[一二三四五六七八九十百千零○〇]+条\s |\Z)',
        re.MULTILINE | re.DOTALL

    )

        # 先提取层级结构
        lines = text.split('\n')
        line_positions = {}  # 记录每行的位置
        pos = 0
        for i, line in enumerate(lines):
            line_positions[i] = pos
            pos += len(line) + 1

        # 构建位置到层级的映射
        hierarchy_at_pos = []
        for i, line in enumerate(lines):
            line = line.strip()
            if book_pattern.match(line):
                current_book = book_pattern.match(line).group(0)
                current_sub_book = ""
                current_chapter = ""
                current_section = ""
            elif sub_book_pattern.match(line):
                current_sub_book = sub_book_pattern.match(line).group(0)
                current_chapter = ""
                current_section = ""
            elif chapter_pattern.match(line):
                current_chapter = chapter_pattern.match(line).group(0)
                current_section = ""
            elif section_pattern.match(line):
                current_section = section_pattern.match(line).group(0)

            hierarchy_at_pos.append({
                "book": current_book,
                "sub_book": current_sub_book,
                "chapter": current_chapter,
                "section": current_section,
            })

        # 提取条文
        # 使用更简单的方式：按"第X条"分割
        article_splits = re.split(r'(?=第[一二三四五六七八九十百千零○〇]+条\s)', text)

        current_book = ""
        current_sub_book = ""
        current_chapter = ""
        current_section = ""

        for split in article_splits:
            split = split.strip()
            if not split:
               continue
            # 更新层级
            for line in split.split('\n'):
                line = line.strip()
                if book_pattern.match(line):
                    current_book = line
                    current_sub_book = ""
                    current_chapter = ""
                    current_section = ""
                elif sub_book_pattern.match(line):
                    current_sub_book = line
                    current_chapter = ""
                    current_section = ""
                elif chapter_pattern.match(line):
                    current_chapter = line
                    current_section = ""
                elif section_pattern.match(line):
                    current_section = line

            # 提取条文
            article_match = re.match(
                r'(第[一二三四五六七八九十百千零○〇]+条)\s+(.+)',
                split, re.DOTALL
            )

            if article_match:
                article_num = article_match.group(1)
                article_content = article_match.group(2).strip()
                article_num_int = self._chinese_num_to_int(article_num)

                full_path = " > ".join(filter(None, [
                    law_name, current_book, current_sub_book,
                    current_chapter, current_section, article_num
                ]))

                articles.append(LawArticle(
                    law_name=law_name,
                    article_number=article_num,
                    article_number_int=article_num_int,
                    content=article_content,
                    book=current_book,
                    sub_book=current_sub_book,
                    chapter=current_chapter,
                    section=current_section,
                    full_path=full_path,
                    metadata={
                        "source": f"{law_name}.txt",
                        "article_num_int": article_num_int,
                    }
                ))

        return articles


    @staticmethod
    def _chinese_num_to_int(chinese_num: str) -> int:
        """中文数字转阿拉伯数字（简化版）"""
        # 去掉"第"和"条"
        num_str = chinese_num.replace("第", "").replace("条", "").strip()

        cn_nums = {
            '零': 0, '〇': 0, '○': 0, '一': 1, '二': 2, '三': 3,
            '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9,
            '十': 10, '百': 100, '千': 1000
        }

        result = 0
        current = 0

        for char in num_str:
            if char in cn_nums:
                val = cn_nums[char]
                if val >= 10:
                    if current == 0:
                        current = 1
                    result += current * val
                    current = 0
                else:
                    current = val

        result += current
        return result

