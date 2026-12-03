"""Local editor for source-linked learning memories."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QHBoxLayout,QInputDialog,
    QLabel,QLineEdit,QMessageBox,QPushButton,QTableWidget,QTableWidgetItem,QVBoxLayout,QWidget)

from .long_term_memory import KINDS


class MemoryPanel(QWidget):
    def __init__(self,memory):
        super().__init__();self.memory=memory;self.setWindowTitle('长期记忆');self.resize(900,560)
        layout=QVBoxLayout(self);top=QHBoxLayout()
        self.enabled=QCheckBox('启用长期记忆');self.enabled.setChecked(memory.enabled)
        self.enabled.toggled.connect(self.toggle_enabled);top.addWidget(self.enabled)
        self.filter=QComboBox();self.filter.addItem('全部',None)
        for kind,label in KINDS.items():self.filter.addItem(label,kind)
        self.filter.currentIndexChanged.connect(self.refresh_data);top.addWidget(self.filter)
        refresh=QPushButton('刷新');refresh.clicked.connect(self.refresh_data);top.addWidget(refresh);layout.addLayout(top)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['类型','主题','内容','状态','更新时间','来源'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True);layout.addWidget(self.table)
        add=QHBoxLayout();self.new_preference=QLineEdit();self.new_preference.setPlaceholderText('输入你确认的学习偏好')
        add.addWidget(self.new_preference);button=QPushButton('新增偏好');button.clicked.connect(self.add_preference);add.addWidget(button);layout.addLayout(add)
        actions=QHBoxLayout()
        for label,callback in [('编辑所选',self.edit_selected),('标记已解决/完成',self.resolve_selected),
            ('恢复未解决',self.reopen_selected),('删除所选',self.delete_selected),('清空记忆',self.clear_memory)]:
            button=QPushButton(label);button.clicked.connect(callback);actions.addWidget(button)
        layout.addLayout(actions)
        note=QLabel('记忆只保存在本机；只有对话时手动勾选，才会附带给 DeepSeek。清空默认保留学习待办。')
        note.setWordWrap(True);layout.addWidget(note);self.refresh_data()

    def toggle_enabled(self,enabled):self.memory.set_enabled(enabled);self.refresh_data()

    def refresh_data(self,*args):
        self.enabled.blockSignals(True);self.enabled.setChecked(self.memory.enabled);self.enabled.blockSignals(False)
        rows=self.memory.items(self.filter.currentData());self.table.setRowCount(len(rows))
        for n,row in enumerate(rows):
            for column,value in enumerate((KINDS.get(row['kind'],row['kind']),row['topic'],row['content'],
                row['status'],row['updated_at'][:19],row['source']+' '+', '.join(row['source_ids']))):
                cell=QTableWidgetItem(str(value));cell.setData(Qt.ItemDataRole.UserRole,row['id'])
                self.table.setItem(n,column,cell)
        self.table.resizeColumnsToContents()

    def selected(self):
        row=self.table.currentRow()
        return self.memory.item(self.table.item(row,0).data(Qt.ItemDataRole.UserRole)) if row>=0 and self.table.item(row,0) else None

    def add_preference(self):
        if self.memory.remember('preference',self.new_preference.text(),source='user'):
            self.new_preference.clear();self.refresh_data()

    def edit_selected(self):
        item=self.selected()
        if not item:return
        text,ok=QInputDialog.getMultiLineText(self,'编辑记忆','内容',item['content'])
        if ok and self.memory.edit(item['id'],text):self.refresh_data()

    def resolve_selected(self):
        item=self.selected()
        if item and self.memory.set_status(item['id'],'done' if item['kind']=='todo' else 'resolved'):self.refresh_data()

    def reopen_selected(self):
        item=self.selected()
        if item and self.memory.set_status(item['id'],'open' if item['kind'] in {'todo','open_question'} else 'active'):
            self.refresh_data()

    def delete_selected(self):
        item=self.selected()
        if item and self.memory.forget(item['id']):self.refresh_data()

    def clear_memory(self):
        if QMessageBox.question(self,'清空记忆','清空长期记忆？学习待办会保留。',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            self.memory.clear();self.refresh_data()
