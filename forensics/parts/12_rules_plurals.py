def stem(word: str) -> str:
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def name_tokens(text: str) -> set:
    words = re.sub(r"[_\W]+", " ", text.lower()).split()
    return {stem(word) for word in words if word not in STOPWORDS}


print(missing_focus_items("report", ["Purpose", "Main finding", "Key metric", "Conclusion", "Recommendation"]))
print(missing_focus_items("correspondence", ["Sender", "Recipient", "Purpose", "Requested action", "Deadline"]))
print(missing_focus_items("invoice", ["vendor", "customer", "invoice number", "line items"]))
