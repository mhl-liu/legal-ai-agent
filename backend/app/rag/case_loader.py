"""
案例文档解析器

支持格式：
- PDF（最高人民法院指导性案例）
- TXT（纯文本案例）

解析策略：
1. 按固定结构段落切分（关键词、裁判要点、基本案情、裁判结果、裁判理由、相关法条）
2. 提取元数据（案号、关键词、相关法条）
3. 输出结构化 CaseDocument 对象

修改记录：
- 修复 _clean_text 中 re.sub(r'\s*', '', text) 会删除所有空白的 bug
- 加入 logger
"""
import re
from pathlib import Path
from typing import List, Optional, Dict
from dataclasses import dataclass, field

from app.core.logging import get_logger

logger = get_logger("case_loader")


@dataclass
class CaseDocument:
    """结构化案例文档"""
    # 基本信息
    case_id: str                          # 唯一 ID（如 "guiding_279"）
    case_number: str                      # 案例编号（如 "指导性案例279号"）
    title: str                            # 案例标题
    publish_date: str                     # 发布日期
    source: str                           # 来源（如 "最高人民法院"）
    case_type: str                        # 案例类型（guiding/typical/reference）

    # 结构化内容
    keywords: List[str] = field(default_factory=list)          # 关键词
    ruling_points: List[str] = field(default_factory=list)     # 裁判要点
    basic_facts: str = ""                                       # 基本案情
    ruling_result: str = ""                                     # 裁判结果
    ruling_reason: str = ""                                     # 裁判理由
    related_laws: List[str] = field(default_factory=list)      # 相关法条

    # 元数据
    court: str = ""                       # 审理法院
    case_code: str = ""                   # 案号（如 "(2020)最高法知民终155号"）
    parties: Dict[str, str] = field(default_factory=dict)  # 当事人
    metadata: Dict = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        """完整文本（用于全文检索）"""
        parts = [
            f"【{self.case_number}】{self.title}",
            f"关键词：{'、'.join(self.keywords)}",
            f"裁判要点：{'；'.join(self.ruling_points)}",
            f"基本案情：{self.basic_facts}",
            f"裁判理由：{self.ruling_reason}",
        ]
        return "\n".join(parts)

    @property
    def summary_for_embedding(self) -> str:
        """用于 embedding 的摘要文本（聚焦裁判要点和案情）"""
        return (
            f"{self.title}\n"
            f"关键词：{'、'.join(self.keywords)}\n"
            f"裁判要点：{'；'.join(self.ruling_points)}\n"
            f"基本案情摘要：{self.basic_facts[:500]}"
        )


class CaseDocumentLoader:
    """案例文档加载器"""

    def __init__(self, cases_dir: str = "../data/cases"):
        self.cases_dir = Path(cases_dir)

    def load_all(self) -> List[CaseDocument]:
        """加载目录下所有案例文件"""
        cases = []

        if not self.cases_dir.exists():
            logger.warning("案例目录不存在", path=str(self.cases_dir))
            return cases

        # 加载 PDF 文件
        for pdf_file in self.cases_dir.glob("*.pdf"):
            try:
                case = self.parse_pdf(pdf_file)
                if case:
                    cases.append(case)
                    logger.info("PDF 解析成功", file=pdf_file.name, case_number=case.case_number)
            except Exception as e:
                logger.error("PDF 解析失败", file=pdf_file.name, error=str(e))

        # 加载 TXT 文件
        for txt_file in self.cases_dir.glob("*.txt"):
            try:
                case = self.parse_txt(txt_file)
                if case:
                    cases.append(case)
                    logger.info("TXT 解析成功", file=txt_file.name, case_number=case.case_number)
            except Exception as e:
                logger.error("TXT 解析失败", file=txt_file.name, error=str(e))

        logger.info("案例加载完成", total=len(cases))
        return cases

    def parse_pdf(self, file_path: Path) -> Optional[CaseDocument]:
        """解析 PDF 格式的案例文档"""
        import PyPDF2

        text = ""
        with open(file_path, "rb") as f:
            reader = PyPDF2.PdfReader(f)
            for page in reader.pages:
                page_text = page.extract_text()
                if page_text:
                    text += page_text + "\n"

        if not text.strip():
            return None

        return self._parse_case_text(text, source_file=file_path.name)

    def parse_txt(self, file_path: Path) -> Optional[CaseDocument]:
        """解析 TXT 格式的案例文档"""
        text = file_path.read_text(encoding="utf-8")
        if not text.strip():
            return None
        return self._parse_case_text(text, source_file=file_path.name)

    def _parse_case_text(self, text: str, source_file: str = "") -> Optional[CaseDocument]:
        """
        解析案例文本，提取结构化信息

        支持的结构：
        - 指导性案例XXX号
        - 关键词
        - 裁判要点
        - 基本案情
        - 裁判结果
        - 裁判理由
        - 相关法条
        """
        # 清理文本
        text = self._clean_text(text)

        # 提取案例编号
        case_number = ""
        case_num_match = re.search(r'指导性案例(\d+)号', text)
        if case_num_match:
            case_number = f"指导性案例{case_num_match.group(1)}号"
            case_id = f"guiding_{case_num_match.group(1)}"
            case_type = "guiding"
        else:
            # 尝试匹配其他格式
            typical_match = re.search(r'典型案例[：:]?\s*(.+?)(?:\n|$)', text)
            if typical_match:
                case_number = typical_match.group(0).strip()
                case_id = f"typical_{hash(text[:100]) % 100000}"
                case_type = "typical"
            else:
                case_id = f"case_{hash(text[:100]) % 100000}"
                case_number = "未编号案例"
                case_type = "reference"

        # 提取标题
        title = self._extract_title(text)

        # 提取发布日期
        publish_date = ""
        date_match = re.search(r'(\d{4}年\d{1,2}月\d{1,2}日)发布', text)
        if date_match:
            publish_date = date_match.group(1)

        # 按段落切分
        sections = self._split_sections(text)

        # 提取关键词
        keywords = self._extract_keywords(sections.get("关键词", ""))

        # 提取裁判要点
        ruling_points = self._extract_ruling_points(sections.get("裁判要点", ""))

        # 提取相关法条
        related_laws = self._extract_related_laws(sections.get("相关法条", ""))

        # 提取案号
        case_code = ""
        code_match = re.search(r'[（(](\d{4})[）)][^\s]*号', text)
        if code_match:
            case_code = code_match.group(0)

        return CaseDocument(
            case_id=case_id,
            case_number=case_number,
            title=title,
            publish_date=publish_date,
            source="最高人民法院" if "最高人民法院" in text else "未知",
            case_type=case_type,
            keywords=keywords,
            ruling_points=ruling_points,
            basic_facts=sections.get("基本案情", ""),
            ruling_result=sections.get("裁判结果", ""),
            ruling_reason=sections.get("裁判理由", ""),
            related_laws=related_laws,
            court="最高人民法院" if "最高人民法院" in text else "",
            case_code=case_code,
            metadata={"source_file": source_file},
        )

    def _clean_text(self, text: str) -> str:
        """清理文本"""
        # 去除页眉页脚（URL、页码等）
        text = re.sub(r'https?://\S+', '', text)
        text = re.sub(r'Page \d+ of \d+', '', text)
        text = re.sub(r'\d+/\d+/\d+,\s*\d+:\d+\s*(AM|PM)', '', text)
        # 合并多余换行（3个以上换行合并为2个）
        text = re.sub(r'\n{3,}', '\n\n', text)
        # 合并多余空格（2个以上空格合并为1个）
        text = re.sub(r' {2,}', ' ', text)
        # 去除行首多余空格（保留正常缩进）
        text = re.sub(r'^\s{4,}', '', text, flags=re.MULTILINE)
        return text.strip()

    def _extract_title(self, text: str) -> str:
        """提取案例标题"""
        # 匹配 "XXX诉XXX...纠纷案"
        title_match = re.search(r'(.{2,30}诉.{2,30}(?:纠纷|争议)案)', text)
        if title_match:
            return title_match.group(1).strip()

        # 匹配案例号后面的内容
        after_num = re.search(r'指导性案例\d+号\s*(.+?)(?:\n|（)', text)
        if after_num:
            return after_num.group(1).strip()

        return "未知案例"

    def _split_sections(self, text: str) -> Dict[str, str]:
        """按段落标题切分文本"""
        sections = {}

        # 定义段落标题
        section_headers = [
            "关键词", "裁判要点", "基本案情",
            "裁判结果", "裁判理由", "相关法条",
        ]

        # 构建正则：匹配段落标题
        pattern = '|'.join([re.escape(h) for h in section_headers])
        splits = re.split(f'({pattern})', text)

        current_header = None
        for part in splits:
            part = part.strip()
            if part in section_headers:
                current_header = part
            elif current_header:
                sections[current_header] = part
                current_header = None

        return sections

    def _extract_keywords(self, text: str) -> List[str]:
        """提取关键词"""
        if not text:
            return []
        # 按 / 、 空格 分割
        keywords = re.split(r'[/、\s]+', text)
        return [k.strip() for k in keywords if k.strip() and len(k.strip()) > 1]

    def _extract_ruling_points(self, text: str) -> List[str]:
        """提取裁判要点（按编号切分）"""
        if not text:
            return []

        # 按 "1." "2." 或 "一、" "二、" 切分
        points = re.split(r'(?:\d+\.|[一二三四五六七八九十]+[、.])', text)
        points = [p.strip() for p in points if p.strip() and len(p.strip()) > 10]

        if not points:
            # 没有编号，整段作为一个要点
            points = [text.strip()]

        return points

    def _extract_related_laws(self, text: str) -> List[str]:
        """提取相关法条"""
        if not text:
            return []

        # 匹配 "《XXX》第X条" 格式
        laws = re.findall(r'《[^》]+》[^《]*?第\d+条', text)
        if laws:
            return laws

        # 降级：按句号切分
        parts = [p.strip() for p in text.split('。') if '第' in p and '条' in p]
        return parts if parts else [text.strip()]

















#
# """
# 案例文档解析器
#
# 支持格式：
# - PDF（最高人民法院指导性案例）
# - TXT（纯文本案例）
#
# 解析策略：
# 1. 按固定结构段落切分（关键词、裁判要点、基本案情、裁判结果、裁判理由、相关法条）
# 2. 提取元数据（案号、关键词、相关法条）
# 3. 输出结构化 CaseDocument 对象
# """
# import re
# from pathlib import Path
# from typing import List, Optional, Dict
# from dataclasses import dataclass, field
#
#
# @dataclass
# class CaseDocument:
#     """结构化案例文档"""
#     # 基本信息
#     case_id: str                          # 唯一 ID（如 "guiding_279"）
#     case_number: str                      # 案例编号（如 "指导性案例279号"）
#     title: str                            # 案例标题
#     publish_date: str                     # 发布日期
#     source: str                           # 来源（如 "最高人民法院"）
#     case_type: str                        # 案例类型（guiding/typical/reference）
#
#     # 结构化内容
#     keywords: List[str] = field(default_factory=list)          # 关键词
#     ruling_points: List[str] = field(default_factory=list)     # 裁判要点
#     basic_facts: str = ""                                       # 基本案情
#     ruling_result: str = ""                                     # 裁判结果
#     ruling_reason: str = ""                                     # 裁判理由
#     related_laws: List[str] = field(default_factory=list)      # 相关法条
#
#     # 元数据
#     court: str = ""                       # 审理法院
#     case_code: str = ""                   # 案号（如 "(2020)最高法知民终155号"）
#     parties: Dict[str, str] = field(default_factory=dict)  # 当事人
#     metadata: Dict = field(default_factory=dict)
#
#     @property
#     def full_text(self) -> str:
#         """完整文本（用于全文检索）"""
#         parts = [
#             f"【{self.case_number}】{self.title}",
#             f"关键词：{'、'.join(self.keywords)}",
#             f"裁判要点：{'；'.join(self.ruling_points)}",
#             f"基本案情：{self.basic_facts}",
#             f"裁判理由：{self.ruling_reason}",
#         ]
#         return "".join(parts)
#
#     @property
#     def summary_for_embedding(self) -> str:
#         """用于 embedding 的摘要文本（聚焦裁判要点和案情）"""
#         return (
#             f"{self.title}"
#             f"关键词：{'、'.join(self.keywords)}"
#             f"裁判要点：{'；'.join(self.ruling_points)}"
#             f"基本案情摘要：{self.basic_facts[:500]}"
#         )
#
#
# class CaseDocumentLoader:
#     """案例文档加载器"""
#
#     def __init__(self, cases_dir: str = "data/cases"):
#         self.cases_dir = Path(cases_dir)
#
#     def load_all(self) -> List[CaseDocument]:
#         """加载目录下所有案例文件"""
#         cases = []
#
#         if not self.cases_dir.exists():
#             print(f"⚠️ 案例目录不存在: {self.cases_dir}")
#             return cases
#
#         # 加载 PDF 文件
#         for pdf_file in self.cases_dir.glob("*.pdf"):
#             try:
#                 case = self.parse_pdf(pdf_file)
#                 if case:
#                     cases.append(case)
#                     print(f"  ✓ {pdf_file.name} → {case.case_number}")
#             except Exception as e:
#                 print(f"  ✗ {pdf_file.name} 解析失败: {e}")
#
#         # 加载 TXT 文件
#         for txt_file in self.cases_dir.glob("*.txt"):
#             try:
#                 case = self.parse_txt(txt_file)
#                 if case:
#                     cases.append(case)
#                     print(f"  ✓ {txt_file.name} → {case.case_number}")
#             except Exception as e:
#                 print(f"  ✗ {txt_file.name} 解析失败: {e}")
#
#         print(f"✓ 共加载 {len(cases)} 个案例")
#         return cases
#
#     def parse_pdf(self, file_path: Path) -> Optional[CaseDocument]:
#         """解析 PDF 格式的案例文档"""
#         import PyPDF2
#
#         text = ""
#         with open(file_path, "rb") as f:
#             reader = PyPDF2.PdfReader(f)
#             for page in reader.pages:
#                 page_text = page.extract_text()
#                 if page_text:
#                     text += page_text + ""
#
#         if not text.strip():
#             return None
#
#         return self._parse_case_text(text, source_file=file_path.name)
#
#     def parse_txt(self, file_path: Path) -> Optional[CaseDocument]:
#         """解析 TXT 格式的案例文档"""
#         text = file_path.read_text(encoding="utf-8")
#         if not text.strip():
#             return None
#         return self._parse_case_text(text, source_file=file_path.name)
#
#     def _parse_case_text(self, text: str, source_file: str = "") -> Optional[CaseDocument]:
#         """
#         解析案例文本，提取结构化信息
#
#         支持的结构：
#         - 指导性案例XXX号
#         - 关键词
#         - 裁判要点
#         - 基本案情
#         - 裁判结果
#         - 裁判理由
#         - 相关法条
#         """
#         # 清理文本
#         text = self._clean_text(text)
#
#         # 提取案例编号
#         case_number = ""
#         case_num_match = re.search(r'指导性案例(\d+)号', text)
#         if case_num_match:
#             case_number = f"指导性案例{case_num_match.group(1)}号"
#             case_id = f"guiding_{case_num_match.group(1)}"
#             case_type = "guiding"
#         else:
#             # 尝试匹配其他格式
#             typical_match = re.search(r'典型案例[：:]?\s*(.+?)(?:|$)', text)
#             if typical_match:
#                 case_number = typical_match.group(0).strip()
#                 case_id = f"typical_{hash(text[:100]) % 100000}"
#                 case_type = "typical"
#             else:
#                 case_id = f"case_{hash(text[:100]) % 100000}"
#                 case_number = "未编号案例"
#                 case_type = "reference"
#
#         # 提取标题
#         title = self._extract_title(text)
#
#         # 提取发布日期
#         publish_date = ""
#         date_match = re.search(r'(\d{4}年\d{1,2}月\d{1,2}日)发布', text)
#         if date_match:
#             publish_date = date_match.group(1)
#
#         # 按段落切分
#         sections = self._split_sections(text)
#
#         # 提取关键词
#         keywords = self._extract_keywords(sections.get("关键词", ""))
#
#         # 提取裁判要点
#         ruling_points = self._extract_ruling_points(sections.get("裁判要点", ""))
#
#         # 提取相关法条
#         related_laws = self._extract_related_laws(sections.get("相关法条", ""))
#
#         # 提取案号
#         case_code = ""
#         code_match = re.search(r'[（(](\d{4})[）)][^\s]*号', text)
#         if code_match:
#             case_code = code_match.group(0)
#
#         return CaseDocument(
#             case_id=case_id,
#             case_number=case_number,
#             title=title,
#             publish_date=publish_date,
#             source="最高人民法院" if "最高人民法院" in text else "未知",
#             case_type=case_type,
#             keywords=keywords,
#             ruling_points=ruling_points,
#             basic_facts=sections.get("基本案情", ""),
#             ruling_result=sections.get("裁判结果", ""),
#             ruling_reason=sections.get("裁判理由", ""),
#             related_laws=related_laws,
#             court="最高人民法院" if "最高人民法院" in text else "",
#             case_code=case_code,
#             metadata={"source_file": source_file},
#         )
#
#     def _clean_text(self, text: str) -> str:
#         """清理文本"""
#         # 去除页眉页脚（URL、页码等）
#         text = re.sub(r'https?://\S+', '', text)
#         text = re.sub(r'Page \d+ of \d+', '', text)
#         text = re.sub(r'\d+/\d+/\d+,\s*\d+:\d+\s*(AM|PM)', '', text)
#         # 合并多余空白
#         text = re.sub(r'\s*', '', text)
#         # 去除行首空格（中文排版的全角空格）
#         text = re.sub(r'^\s+', '', text, flags=re.MULTILINE)
#         return text.strip()
#
#     def _extract_title(self, text: str) -> str:
#         """提取案例标题"""
#         # 匹配 "XXX诉XXX...纠纷案"
#         title_match = re.search(r'(.{2,30}诉.{2,30}(?:纠纷|争议)案)', text)
#         if title_match:
#             return title_match.group(1).strip()
#
#         # 匹配案例号后面的内容
#         after_num = re.search(r'指导性案例\d+号\s*(.+?)(?:|（)', text)
#         if after_num:
#             return after_num.group(1).strip()
#
#         return "未知案例"
#
#     def _split_sections(self, text: str) -> Dict[str, str]:
#         """按段落标题切分文本"""
#         sections = {}
#
#         # 定义段落标题
#         section_headers = [
#             "关键词", "裁判要点", "基本案情",
#             "裁判结果", "裁判理由", "相关法条",
#         ]
#
#         # 构建正则：匹配段落标题
#         pattern = '|'.join([re.escape(h) for h in section_headers])
#         splits = re.split(f'({pattern})', text)
#
#         current_header = None
#         for part in splits:
#             part = part.strip()
#             if part in section_headers:
#                 current_header = part
#             elif current_header:
#                 sections[current_header] = part
#                 current_header = None
#
#         return sections
#
#     def _extract_keywords(self, text: str) -> List[str]:
#         """提取关键词"""
#         if not text:
#             return []
#         # 按 / 、 空格 分割
#         keywords = re.split(r'[/、\s]+', text)
#         return [k.strip() for k in keywords if k.strip() and len(k.strip()) > 1]
#
#     def _extract_ruling_points(self, text: str) -> List[str]:
#         """提取裁判要点（按编号切分）"""
#         if not text:
#             return []
#
#         # 按 "1." "2." 或 "一、" "二、" 切分
#         points = re.split(r'(?:\d+\.|[一二三四五六七八九十]+[、.])', text)
#         points = [p.strip() for p in points if p.strip() and len(p.strip()) > 10]
#
#         if not points:
#             # 没有编号，整段作为一个要点
#             points = [text.strip()]
#
#         return points
#
#     def _extract_related_laws(self, text: str) -> List[str]:
#         """提取相关法条"""
#         if not text:
#             return []
#
#         # 匹配 "《XXX》第X条" 格式
#         laws = re.findall(r'《[^》]+》[^《]*?第\d+条', text)
#         if laws:
#             return laws
#
#         # 降级：按句号切分
#         parts = [p.strip() for p in text.split('。') if '第' in p and '条' in p]
#         return parts if parts else [text.strip()]
