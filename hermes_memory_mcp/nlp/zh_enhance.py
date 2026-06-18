"""中文 NLP 增强：jieba 分词 + 技术词典 + 中文实体模式。"""

import re
from typing import List

try:
    import jieba  # type: ignore
    import jieba.posseg as pseg  # type: ignore
    _HAS_JIEBA = True
except ImportError:  # pragma: no cover
    _HAS_JIEBA = False


# 技术词典（按需扩展）
TECH_WORDS = {
    "MCP", "RAG", "LLM", "Agent", "Embedding", "Vector", "ChromaDB",
    "SQLite", "FastAPI", "Flask", "Django", "PyTorch", "TensorFlow",
    "Transformers", "LangChain", "LlamaIndex", "Prompt", "Tokenizer",
    "KnowledgeGraph", "NetworkX", "SentenceTransformer",
    "记忆系统", "知识图谱", "向量数据库", "本地推理", "语义检索",
    "智能体", "工作流", "调度器", "反思机制", "进化引擎",
    "上下文", "思维链", "提示工程", "多模态", "微调",
}


# 加载自定义词典（best-effort）
if _HAS_JIEBA:
    for w in TECH_WORDS:
        jieba.add_word(w)


# 中文停用词补充（local_nlp 已有部分）
ZH_STOPWORDS = {
    "的", "了", "在", "是", "我", "有", "和", "就", "不", "人", "都", "一", "一个",
    "上", "也", "很", "到", "说", "要", "去", "你", "会", "着", "没有", "看", "好",
    "自己", "这", "那", "里", "吗", "呢", "吧", "把", "它", "他", "她",
}


class ZhEnhance:
    """中文 NLP 增强。降级友好：无 jieba 时回退到正则。"""

    @staticmethod
    def tokenize(text: str) -> List[str]:
        """中文分词。"""
        if not _HAS_JIEBA:
            # 降级：每 2~4 字切
            return [text[i:i + 2] for i in range(0, len(text), 2) if text[i].strip()]
        return [t for t in jieba.lcut(text) if t.strip()]

    @staticmethod
    def extract_zh_entities(text: str) -> List[str]:
        """提取中文技术实体。"""
        out = set()

        # 1. 技术词典命中
        for w in TECH_WORDS:
            if w in text:
                out.add(w)

        # 2. 驼峰/英文词
        camel = re.findall(r'\b[A-Z][a-zA-Z]*(?:[A-Z][a-zA-Z]*)*\b', text)
        out.update(camel)

        # 3. 数字+单位/版本
        version_like = re.findall(r'\b[vV]?\d+(?:\.\d+)+\b', text)
        out.update(version_like)

        # 4. 中文前后缀模式
        for pat in [
            r'([\u4e00-\u9fa5A-Za-z0-9_]+)(?:系统|框架|库|工具|服务|引擎|平台|协议|接口|模块|组件)',
            r'(项目|模块|服务|接口)\s*([\u4e00-\u9fa5A-Za-z0-9_]+)',
        ]:
            for m in re.findall(pat, text):
                if isinstance(m, tuple):
                    out.update([x for x in m if x])
                else:
                    out.add(m)

        return list(out)[:10]

    @staticmethod
    def extract_zh_keywords(text: str, top_k: int = 8) -> List[str]:
        """中文关键词（词频 + 位置权重）。"""
        if not _HAS_JIEBA:
            tokens = [text[i:i + 2] for i in range(0, len(text), 2)]
        else:
            # 过滤停用词 + 单字（噪声大）
            tokens = [t for t in jieba.lcut(text) if len(t) > 1 and t not in ZH_STOPWORDS]

        freq: dict = {}
        # 位置权重：标题/开头 token 权重更高
        for idx, t in enumerate(tokens):
            f = freq.get(t, 0) + 1
            if idx < 3:
                f += 0.5
            freq[t] = f

        ranked = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return [w for w, _ in ranked[:top_k]]

    @staticmethod
    def is_chinese_dominant(text: str) -> bool:
        """判断文本是否中文为主。"""
        if not text:
            return False
        zh = len(re.findall(r'[\u4e00-\u9fa5]', text))
        return zh / max(len(text), 1) > 0.3
