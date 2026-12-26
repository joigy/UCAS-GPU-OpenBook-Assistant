"""SQLite FTS5 的中英文分词。中文用相邻二字，保留完整代码标识符和组成词。"""
import re
import unicodedata

def tokenize(text):
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"(?<=[一-鿿])\s+(?=[一-鿿])", "", text)
    tokens = []
    for word in re.findall(r"[一-鿿]+|[a-z0-9_]+(?:\.[a-z0-9_]+)*", text):
        if "一" <= word[0] <= "鿿":
            tokens.extend(word[i:i+2] for i in range(max(1, len(word)-1)))
        else:
            parts = re.findall("[a-z0-9]+", word)
            if len(parts) > 1:
                tokens.append("".join(parts))
            tokens.extend(parts)
    return " ".join(tokens)
