"""Bounded, paginated documents: no scrollbars or inaccessible hidden overflow."""
from .i18n import tr, message, language
from PySide6.QtCore import Qt, Signal, QSizeF, QRectF, QPointF
from PySide6.QtGui import QPainter, QTextDocument, QColor, QFont, QTextCursor, QTextCharFormat, QAbstractTextDocumentLayout
from PySide6.QtWidgets import QWidget, QVBoxLayout, QHBoxLayout, QPushButton, QLabel, QSizePolicy


from .text import text_pages


class DocumentCanvas(QWidget):
    anchorClicked = Signal(str)
    layoutChanged = Signal()
    dragSelected = Signal(int, int)
    doubleClicked = Signal(str)

    def __init__(self):
        super().__init__()
        self.document = QTextDocument(self)
        self.document.setDefaultFont(QFont())
        self.document.setDocumentMargin(10)
        self.page = 0
        self.highlights = []
        self.selection_enabled = False
        self.press_position = None
        self.press_character = None
        self.dragging = False
        self.double_release = False
        self.anchor_tooltips = {}
        self.setMinimumSize(100, 80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)

    def reflow(self):
        self.document.setPageSize(QSizeF(max(80, self.width()), max(60, self.height())))
        self.page = min(self.page, max(0, self.document.pageCount() - 1))
        self.update()
        self.layoutChanged.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.reflow()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("white"))
        offset = self.page * self.document.pageSize().height()
        painter.setClipRect(self.rect())
        painter.translate(0, -offset)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.clip = QRectF(0, offset, self.width(), self.height())
        context.selections = self.highlights
        self.document.documentLayout().draw(painter, context)

    def anchor(self, position):
        return self.document.documentLayout().anchorAt(
            QPointF(position.x(), position.y() + self.page * self.document.pageSize().height()))

    def mouseMoveEvent(self, event):
        if self.selection_enabled and self.press_position is not None and event.buttons() & Qt.LeftButton:
            if (event.position() - self.press_position).manhattanLength() > 5:
                self.dragging = True
                self.dragSelected.emit(self.press_character, self.character_at(event.position()))
        href = self.anchor(event.position())
        self.setCursor(Qt.PointingHandCursor if href else Qt.ArrowCursor)
        self.setToolTip(self.anchor_tooltips.get(href, ""))

    def character_at(self, position):
        point = QPointF(position.x(), position.y() + self.page * self.document.pageSize().height())
        return self.document.documentLayout().hitTest(point, Qt.FuzzyHit)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.press_position = event.position()
            self.press_character = self.character_at(event.position())
            self.dragging = False

    def mouseReleaseEvent(self, event):
        if self.double_release:
            self.double_release = False
            self.press_position = self.press_character = None
            self.dragging = False
            return
        if event.button() == Qt.LeftButton:
            if self.dragging and self.selection_enabled:
                self.dragSelected.emit(self.press_character, self.character_at(event.position()))
            else:
                href = self.anchor(event.position())
                if href:
                    self.anchorClicked.emit(href)
        self.press_position = self.press_character = None
        self.dragging = False

    def mouseDoubleClickEvent(self, event):
        self.double_release = True
        href = self.anchor(event.position())
        if href:
            self.doubleClicked.emit(href)


class PagedText(QWidget):
    anchorClicked = Signal(str)

    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        self.canvas = DocumentCanvas()
        layout.addWidget(self.canvas, 1)
        row = QHBoxLayout()
        self.previous, self.next = QPushButton(tr('上一页')), QPushButton(tr('下一页'))
        self.counter = QLabel("1 / 1")
        self.counter.setAlignment(Qt.AlignCenter)
        self.previous.clicked.connect(lambda: self.turn(-1))
        self.next.clicked.connect(lambda: self.turn(1))
        row.addWidget(self.previous)
        row.addWidget(self.counter, 1)
        row.addWidget(self.next)
        layout.addLayout(row)
        self.canvas.layoutChanged.connect(self.update_counter)
        self.canvas.anchorClicked.connect(self.anchorClicked)

    def setHtml(self, html):
        self.canvas.document.setDefaultStyleSheet(
            "body{color:#213c4c;font-family:'Microsoft YaHei UI';font-size:10pt}"
            "h2{font-size:17pt;color:#126d71}h3{font-size:12pt;color:#244e61}"
            "a{color:#07837c;text-decoration:none}small{color:#617c89}"
            "td,th{padding:5px}p{margin-top:7px;margin-bottom:9px}")
        self.canvas.document.setHtml(html)
        self.canvas.page = 0
        self.canvas.reflow()

    def turn(self, delta):
        self.canvas.page = max(0, min(self.canvas.document.pageCount() - 1, self.canvas.page + delta))
        self.canvas.update()
        self.update_counter()

    def update_counter(self):
        count = max(1, self.canvas.document.pageCount())
        self.counter.setText(f"{self.canvas.page + 1} / {count}")
        self.previous.setEnabled(self.canvas.page > 0)
        self.next.setEnabled(self.canvas.page + 1 < count)

    def toPlainText(self):
        return self.canvas.document.toPlainText()


class TranscriptText(PagedText):
    """Continuous paragraph, stable document layout; color changes do not reflow."""
    wordsSelected = Signal(int, int)
    wordDoubleClicked = Signal(int)

    def __init__(self):
        super().__init__()
        self.words = []
        self.spans = []
        self.active = self.selected = None
        self.selected_range = None
        self.annotations = {}
        self.stress_refs = {}
        self.show_stress = False
        self.show_annotations = True
        self.canvas.selection_enabled = True
        self.canvas.dragSelected.connect(self.drag_words)
        self.canvas.doubleClicked.connect(self.double_word)
        self.canvas.layoutChanged.connect(self.navigation)
        self.setMinimumHeight(160)

    def set_words(self, words, annotations=None, stress_refs=None):
        import html
        from .feedback import note_tooltip
        from PySide6.QtGui import QImage
        from PySide6.QtCore import QUrl
        for name,color in (("pause-review","#b35235"),("pause-observe","#548397")):
            image=QImage(12,12,QImage.Format_ARGB32)
            image.fill(Qt.transparent)
            painter=QPainter(image)
            painter.fillRect(2,2,3,8,QColor(color))
            painter.fillRect(7,2,3,8,QColor(color))
            painter.end()
            self.canvas.document.addResource(QTextDocument.ImageResource,QUrl(name),image)
        self.words = words
        self.annotations = annotations or {}
        if stress_refs is not None:
            self.stress_refs = stress_refs
        self.canvas.anchor_tooltips = {}
        self.spans = []
        position = 0
        fragments = []
        for i, word in enumerate(words):
            text = word["text"]
            # Qt character offsets are UTF-16, not Python Unicode code points.
            length = len(text.encode("utf-16-le")) // 2
            self.spans.append((position, position + length))
            stress = self.stress_refs.get(str(i))
            rendered=[]
            start=0
            for a,b,level in (stress.get("spans",[]) if self.show_stress and stress else []):
                rendered.append(html.escape(text[start:a]))
                rendered.append(f'<span style="font-weight:700;color:{"#087f79" if level==1 else "#729b91"}">{html.escape(text[a:b])}</span>')
                start=b
            rendered.append(html.escape(text[start:]))
            fragments.append(f'<a href="word:{i}" style="color:#294a59;text-decoration:none">{"".join(rendered)}</a>')
            notes = self.annotations.get(str(i), [])
            actionable=[n for n in notes if n["type"]=="issue_link"]
            hints=list(dict.fromkeys(note_tooltip(n) for n in actionable or notes))
            self.canvas.anchor_tooltips[f"word:{i}"] = word["text"] + (
                "\n" + "\n".join(hints[:2]) if hints else tr('\n双击回听 · 拖选词组'))
            position += length
            if stress:
                self.canvas.anchor_tooltips[f"word:{i}"] += tr('\n词典：') + stress["summary"]
            markers = [a for a in self.annotations.get(str(i), []) if "boundary_id" in a]
            if self.show_annotations:
                for marker in markers:
                    import re
                    seconds=re.search(r"\d+(?:\.\d+)?",marker["label"])
                    number=(seconds.group() if seconds else "—")+"s"
                    tag = " \ufffc" + number
                    color = "#b35235" if marker["severity"] == "review" else "#548397"
                    icon="pause-review" if marker["severity"]=="review" else "pause-observe"
                    background="#ffe4e4" if marker["severity"]=="review" else "#edf4f6"
                    fragments.append(f'<a href="boundary:{marker["boundary_id"]}" style="color:{color};background-color:{background};font-weight:700;font-size:9pt"> <img src="{icon}" width="10" height="10"/>{html.escape(number)}</a>')
                    split=marker["type"]=="cohesive_split" and marker["severity"]=="review"
                    label=tr('词组断开') if split else tr('停顿偏长') if marker["severity"]=="review" else tr('停顿')
                    action=tr('前后词连成一组，在组尾换气。') if split else tr('回听前后意群，保留必要换气。')
                    self.canvas.anchor_tooltips[f"boundary:{marker['boundary_id']}"] = label+" "+number+"\n"+action
                    position += len(tag.encode("utf-16-le")) // 2
                cues=[n for n in notes if n["type"]=="issue_link"]
                for cue in cues:
                    color=cue.get("color","#a55948")
                    tag = cue.get("short_label",tr('回听'))
                    href = f"inspect:{cue['issue_index']}"
                    fragments.append(f'<a href="{href}" style="color:{color};background-color:{cue.get("background","#fff0d8")};font-weight:700;font-size:8pt;vertical-align:super">{tag}</a>')
                    self.canvas.anchor_tooltips[href]=note_tooltip(cue)
                    position += len(tag.encode("utf-16-le")) // 2
                ref_notes = [n for n in notes if n["type"].startswith("reference_")]
                if ref_notes:
                    tag = "↔"
                    href = f"reference-diff:{i}"
                    fragments.append(f'<a href="{href}" style="color:#8c69b0;font-size:9pt">{tag}</a>')
                    self.canvas.anchor_tooltips[href] = "\n".join(note_tooltip(n) for n in ref_notes)
                    position += len(tag.encode("utf-16-le")) // 2
            fragments.append(" ")
            position += 1
        self.canvas.document.setDefaultStyleSheet("p{margin:0} a{text-decoration:none}")
        self.canvas.document.setHtml("<p>" + "".join(fragments).rstrip() + "</p>")
        self.active = self.selected = None
        self.selected_range = None
        self.fit()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit()

    def fit(self):
        # Ordinary PTE responses fit in one continuous paragraph. Long recordings
        # retain every word and explicit overflow navigation at readable font size.
        doc = self.canvas.document
        for points in (13, 12, 11, 10):
            doc.setDefaultFont(QFont("Segoe UI", points))
            doc.setPageSize(QSizeF(max(80, self.canvas.width()), max(60, self.canvas.height())))
            if doc.pageCount() <= 1:
                break
        self.canvas.reflow()
        self.set_highlight(self.active, self.selected, follow=False)

    def navigation(self):
        count = self.canvas.document.pageCount()
        for widget in (self.previous, self.next, self.counter):
            widget.setVisible(count > 1)
        self.update_counter()

    def set_highlight(self, active, selected=None, follow=True):
        self.active, self.selected = active, selected
        highlights = []
        if self.show_annotations:
            for key, notes in self.annotations.items():
                index = int(key)
                if index >= len(self.spans):
                    continue
                categories = {n["type"] for n in notes}
                cues=[n for n in notes if n["type"]=="issue_link"]
                if categories & {"duration", "repair", "alignment", "cohesive_split", "sentence", "within_clause",
                                 "stress_contrast", "function_weight", "reference_duration", "reference_pause"} or cues:
                    if not cues and all(n.get("severity")=="neutral" for n in notes):
                        continue
                    cursor = QTextCursor(self.canvas.document)
                    cursor.setPosition(self.spans[index][0])
                    cursor.setPosition(self.spans[index][1], QTextCursor.KeepAnchor)
                    item = QAbstractTextDocumentLayout.Selection()
                    item.cursor = cursor
                    item.format = QTextCharFormat()
                    item.format.setUnderlineStyle(QTextCharFormat.WaveUnderline if cues else
                                                   QTextCharFormat.DotLine if "alignment" in categories else QTextCharFormat.SingleUnderline)
                    if cues:
                        item.format.setBackground(QColor(cues[0].get("background","#fff0d8")))
                    item.format.setUnderlineColor(QColor(cues[0].get("color","#a34808") if cues else
                                                         "#8799a5" if "alignment" in categories else
                                                         "#9470b5" if "stress_contrast" in categories else
                                                         "#bd7041" if "function_weight" in categories else "#c98b20"))
                    highlights.append(item)
        if self.selected_range:
            first, last = self.selected_range
            if 0 <= first <= last < len(self.spans):
                cursor = QTextCursor(self.canvas.document)
                cursor.setPosition(self.spans[first][0])
                cursor.setPosition(self.spans[last][1], QTextCursor.KeepAnchor)
                item = QAbstractTextDocumentLayout.Selection()
                item.cursor = cursor
                item.format = QTextCharFormat()
                item.format.setBackground(QColor("#dcece8"))
                highlights.append(item)
        for index, color, foreground in ((selected, "#e1f0ed", "#294a59"), (active, "#087f79", "white")):
            if index is None or not 0 <= index < len(self.spans):
                continue
            start, end = self.spans[index]
            cursor = QTextCursor(self.canvas.document)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.KeepAnchor)
            selection = QAbstractTextDocumentLayout.Selection()
            selection.cursor = cursor
            selection.format = QTextCharFormat()
            selection.format.setBackground(QColor(color))
            selection.format.setForeground(QColor(foreground))
            highlights.append(selection)
        self.canvas.highlights = highlights
        if follow and active is not None and active < len(self.spans):
            position = self.spans[active][0]
            block = self.canvas.document.findBlock(position)
            line = block.layout().lineForTextPosition(position - block.position())
            if line.isValid():
                y = self.canvas.document.documentLayout().blockBoundingRect(block).y() + line.y()
                self.canvas.page = int(y // max(1, self.canvas.document.pageSize().height()))
                self.update_counter()
        self.canvas.update()

    def drag_words(self, a, b):
        if a is None or b is None or a < 0 or b < 0:
            return
        low, high = sorted([a, b])
        indices = [i for i, (start, end) in enumerate(self.spans) if start <= high and end > low]
        if indices:
            self.selected_range = (indices[0], indices[-1])
            self.set_highlight(self.active, self.selected, follow=False)
            self.wordsSelected.emit(*self.selected_range)

    def double_word(self, href):
        if href.startswith("word:"):
            self.wordDoubleClicked.emit(int(href.split(":")[1]))

    def toggle_annotations(self, enabled):
        self.show_annotations = enabled
        active, selected, selection = self.active, self.selected, self.selected_range
        self.set_words(self.words, self.annotations)
        self.selected_range = selection
        self.set_highlight(active, selected)

    def toggle_stress(self, enabled):
        self.show_stress = enabled
        active, selected, selection = self.active, self.selected, self.selected_range
        self.set_words(self.words, self.annotations)
        self.selected_range = selection
        self.set_highlight(active, selected, follow=False)
