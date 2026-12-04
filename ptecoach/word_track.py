"""A zoom-aware word lane sharing the waveform's plot coordinates."""
from .i18n import tr, message, language
from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QPainter, QColor, QFont, QFontMetrics
from PySide6.QtWidgets import QWidget


class WordTrack(QWidget):
    selected = Signal(int)
    played = Signal(int)

    def __init__(self, graph, parent=None):
        super().__init__(parent)
        self.graph = graph
        self.rows = []
        self.annotations = {}
        self.start, self.end = 0., 1.
        self.active = self.focus = None
        self.rects = []
        self.focus_bubble = None
        self.setFixedHeight(34)
        self.setMouseTracking(True)
        self.setToolTip(tr('单击定位；双击回听。放大时间轴可看清密集单词。'))

    def set_data(self, rows, annotations):
        self.rows, self.annotations = rows, annotations
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor("#f3f8f8"))
        painter.setFont(QFont("Segoe UI", 8))
        metrics = QFontMetrics(painter.font())
        # Plot viewport geometry keeps word boundaries lined up with all tracks.
        viewport = self.graph.plotItem.vb.sceneBoundingRect()
        left = self.graph.mapFromScene(viewport.topLeft()).x()
        right = self.graph.mapFromScene(viewport.topRight()).x()
        width = max(1, right-left)
        span = max(.001, self.end-self.start)
        self.rects = []
        self.focus_bubble = None
        painter.setClipRect(QRectF(left,0,width,self.height()))
        for row in self.rows:
            a,b = row.get("start"),row.get("end")
            if a is None or b is None or b<=self.start or a>=self.end:
                continue
            x = left+(max(a,self.start)-self.start)/span*width
            w = max(1,(min(b,self.end)-max(a,self.start))/span*width)
            rect = QRectF(x,2,w,29)
            i=row["index"]
            color = "#087f79" if i==self.active else "#c8e9e3" if i==self.focus else "#e3eded"
            painter.fillRect(rect, QColor(color))
            painter.setPen(QColor("#ffffff" if i==self.active else "#365566"))
            painter.drawLine(int(x),2,int(x),31)
            if w >= 22:
                text=metrics.elidedText(row["text"],Qt.ElideRight,int(w)-4)
                painter.drawText(rect.adjusted(2,0,-2,0),Qt.AlignCenter,text)
            if self.annotations.get(str(i)):
                notes=self.annotations[str(i)]
                cue=next((n for n in notes if n["type"]=="issue_link"),None)
                painter.fillRect(QRectF(x,29,w,3),QColor(cue.get("color","#b18150") if cue else "#91a8ad"))
            self.rects.append((rect,i))
        focused=next(((rect,i) for rect,i in self.rects if i==self.focus),None)
        if focused and focused[0].width()<45:
            rect,i=focused
            row=next(r for r in self.rows if r["index"]==i)
            text_width=min(140,metrics.horizontalAdvance(row["text"])+10)
            bubble=QRectF(max(left,min(right-text_width,rect.center().x()-text_width/2)),3,text_width,25)
            painter.fillRect(bubble,QColor("#087f79"))
            painter.setPen(QColor("white"))
            painter.drawText(bubble,Qt.AlignCenter,row["text"])
            self.focus_bubble=(bubble,i)

    def at(self, position):
        if self.focus_bubble and self.focus_bubble[0].contains(position):
            return self.focus_bubble[1]
        return next((i for rect,i in self.rects if rect.contains(position)),None)

    def mouseMoveEvent(self,event):
        i=self.at(event.position())
        self.setCursor(Qt.PointingHandCursor if i is not None else Qt.ArrowCursor)
        if i is not None:
            row=next(r for r in self.rows if r["index"]==i)
            notes=self.annotations.get(str(i),[])
            from .feedback import note_tooltip
            cues=[n for n in notes if n["type"]=="issue_link"]
            self.setToolTip(f"{row['text']} · {row['start']:.3f}–{row['end']:.3f}s\n"
                            + "\n".join(list(dict.fromkeys(note_tooltip(n) for n in cues or notes))[:2]))
        else:
            self.setToolTip("")

    def mousePressEvent(self,event):
        i=self.at(event.position())
        if event.button()==Qt.LeftButton and i is not None:
            self.selected.emit(i)

    def mouseDoubleClickEvent(self,event):
        i=self.at(event.position())
        if event.button()==Qt.LeftButton and i is not None:
            self.played.emit(i)
