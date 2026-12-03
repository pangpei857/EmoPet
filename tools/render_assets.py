"""Render the current app icon and an overview of the cat animations."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication
from study_pet.cat_animation import animations, draw_cat, pet_icon
from study_pet.pikachu import ACTION_LABELS

root=Path(__file__).resolve().parent.parent
app=QApplication.instance() or QApplication([])
(root/'assets').mkdir(exist_ok=True)
(root/'.artifacts').mkdir(exist_ok=True)
if not pet_icon().pixmap(256,256).save(str(root/'assets/cat.ico')):
    raise RuntimeError('Could not write the application icon')
image=QImage(1040,915,QImage.Format.Format_ARGB32)
image.fill(QColor('#F8F4E8'))
p=QPainter(image)
idle=animations()['idle']
factor=min(236/idle.width,253/idle.height)
art_width,art_height=idle.width*factor,idle.height*factor
for i,(mood,label) in enumerate(ACTION_LABELS.items()):
    row,col=divmod(i,4)
    x,y=col*260,row*305
    duration=animations()[mood].milliseconds/1000
    draw_cat(p,QRectF(x+(260-art_width)/2,y+259-art_height,art_width,art_height),duration*.42,mood)
    p.setPen(QColor('#77521E'));p.setFont(QFont('Microsoft YaHei UI',12))
    p.drawText(QRectF(x,y+260,260,35),Qt.AlignmentFlag.AlignCenter,label)
p.end()
if not image.save(str(root/'.artifacts/cat-actions.png')):raise RuntimeError('Could not save actions')
print('Rendered cat icon and action overview')
