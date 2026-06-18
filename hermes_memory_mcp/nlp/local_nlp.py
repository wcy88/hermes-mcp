"""本地 NLP：保留 v1.0 全部能力（实体/摘要/关键词/矛盾检测）。"""

import re
from typing import List


class LocalNLP:
    """纯本地 NLP 处理，支持中英文混合文本（无 API）。"""

    STOPWORDS = {
        'the', 'and', 'for', 'are', 'but', 'not', 'you', 'all', 'can', 'had', 'her',
        'was', 'one', 'our', 'out', 'day', 'get', 'has', 'him', 'his', 'how',
        'its', 'may', 'new', 'now', 'old', 'see', 'two', 'way', 'who', 'boy',
        'did', 'she', 'use', 'man', 'men', 'run', 'sun', 'what', 'with', 'have',
        'from', 'they', 'know', 'want', 'been', 'good', 'much', 'some', 'time',
        'very', 'when', 'come', 'here', 'just', 'like', 'long', 'make', 'many',
        'over', 'such', 'take', 'than', 'them', 'well', 'were', 'will', 'said',
        'each', 'which', 'their', 'would', 'there', 'could', 'other', 'after',
        'first', 'never', 'these', 'think', 'where', 'being', 'every', 'great',
        'might', 'shall', 'still', 'those', 'while', 'this', 'that',
        # 常见中文停用词
        '的', '了', '在', '是', '我', '有', '和', '就', '不', '人', '都', '一', '一个',
        '上', '也', '很', '到', '说', '要', '去', '你', '会', '着', '没有', '看', '好',
        '自己', '这', '那', '里', '吗', '呢', '吧', '把', '它', '他', '她',
    }

    @staticmethod
    def extract_entities(text: str) -> List[str]:
        """基于规则的实体提取（英文）。"""
        entities = set()

        # 英文专有名词
        english = re.findall(r'\b[A-Z][a-zA-Z]*(?:\s+[A-Z][a-zA-Z]*)+\b', text)
        entities.update(english)

        # 中文引号内容
        quoted = re.findall(r'["\u300c\u300e](.+?)["\u300d\u300f]', text)
        entities.update(quoted)

        # 技术术语模式
        tech = re.findall(
            r'([a-zA-Z0-9_]+(?:\.[a-zA-Z0-9_]+)*)\s*(?:系统|框架|库|算法|模型|协议|API|接口|引擎|平台|工具|语言|方法)',
            text
        )
        entities.update(tech)

        # 驼峰命名
        camel = re.findall(r'\b[a-z]+(?:[A-Z][a-z]+)+\b', text)
        entities.update(camel)

        # 全大写缩写
        acronyms = re.findall(r'\b[A-Z]{2,}\b', text)
        entities.update(acronyms)

        return list(entities)[:10]

    @staticmethod
    def summarize(text: str, max_length: int = 120) -> str:
        """基于规则的本地摘要。"""
        # 同时处理中英文句子分隔
        sentences = re.split(r'[。！？\n.!?]', text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 5]

        if not sentences:
            return text[:max_length]

        scored = []
        for s in sentences:
            score = 0
            score += len(re.findall(r'\d+', s)) * 2
            score += len(re.findall(r'[A-Z]{2,}', s)) * 3
            score += len(re.findall(
                r'(?:问题|错误|方案|解决|优化|建议|结论|关键|核心|重要|决策|架构|设计|bug|fix|error|solution|实现|完成)',
                s
            )) * 5
            scored.append((score, s))

        scored.sort(reverse=True)
        top = [s for _, s in scored[:2]]
        summary = ' | '.join(top)

        if len(summary) > max_length:
            summary = summary[:max_length - 3] + '...'
        return summary

    @staticmethod
    def extract_keywords(text: str) -> List[str]:
        """提取关键词（英文为主）。"""
        words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
        words = [w for w in words if w not in LocalNLP.STOPWORDS]

        freq = {}
        for w in words:
            freq[w] = freq.get(w, 0) + 1
        sorted_words = sorted(freq.items(), key=lambda x: x[1], reverse=True)
        return [w for w, _ in sorted_words[:8]]

    @staticmethod
    def detect_contradictions(new_text: str, existing_texts: List[str]) -> List[str]:
        """检测潜在矛盾（基于否定词模式）。"""
        contradictions: List[str] = []
        negations = re.findall(r'(?:不|没|无|非|禁止|避免|不要|勿|切忌).{2,12}', new_text)

        for neg in negations:
            positive = (
                neg.replace('不', '').replace('没', '')
                   .replace('无', '').replace('非', '')
                   .replace('禁止', '').replace('避免', '')
                   .replace('不要', '').replace('勿', '').replace('切忌', '')
            )
            if len(positive) > 3:
                for existing in existing_texts:
                    if positive in existing:
                        contradictions.append(f"潜在矛盾: '{neg}' vs 已有 '{positive}'")
                        break

        return contradictions[:3]

    @staticmethod
    def make_headline(text: str, max_length: int = 30) -> str:
        """抽取一句话作为标题。"""
        s = re.split(r'[。！？\n.!?]', text, maxsplit=1)[0].strip()
        if not s:
            return text[:max_length]
        if len(s) > max_length:
            return s[:max_length - 1] + "…"
        return s
