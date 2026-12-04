"""Pure, lossless text pagination helpers."""
def text_pages(text, max_characters=400, max_lines=10):
    """Lossless bounded input pages, including pasted text with many newlines."""
    pages, page, lines = [], "", 1
    for character in text:
        if len(page) >= max_characters or (character == "\n" and lines >= max_lines):
            pages.append(page)
            page, lines = "", 1
        page += character
        lines += character == "\n"
    if page or not pages:
        pages.append(page)
    return pages

