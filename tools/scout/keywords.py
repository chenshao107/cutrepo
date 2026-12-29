"""Extract short, distinctive phrases without a tokenizer or model."""
from collections import Counter
import math
import re


def _phrases(text):
    for word in re.findall(r'[一-鿿]+|[a-zA-Z0-9]+', text.casefold()):
        if word.isascii():
            yield word
            continue
        for size in range(2, 6):
            for i in range(len(word) - size + 1):
                phrase = word[i:i + size]
                if len(set(phrase)) > 1:
                    yield phrase


def keywords(documents, count=4):
    """Map caller-defined keys to phrases, keeping document order."""
    if count < 1:
        raise ValueError('关键词数必须为正')
    counts = {key: Counter(_phrases(text)) for key, text in documents.items()}
    frequency = Counter(term for terms in counts.values() for term in terms)
    result = {}
    for key, terms in counts.items():
        def weight(term):
            rarity = math.log((1 + len(counts)) / (1 + frequency[term]))
            length = 1 if term.isascii() else (len(term) / 2) ** .36
            return (1 + math.log(terms[term])) * (rarity + .1) * length

        chosen = []
        used = set()
        for term in sorted(terms, key=weight, reverse=True):
            pairs = set(zip(term, term[1:])) if not term.isascii() else set()
            if used.isdisjoint(pairs):
                chosen.append(term)
                used.update(pairs)
                if len(chosen) == count:
                    break
        result[key] = chosen
    return result
