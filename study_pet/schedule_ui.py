"""Compact local schedule editor inside Companion Center."""
from datetime import datetime,timedelta
from PySide6.QtCore import Qt,QDateTime,Signal
from PySide6.QtWidgets import (QAbstractItemView,QCheckBox,QComboBox,QDateTimeEdit,QDialog,QDialogButtonBox,
    QFormLayout,QHBoxLayout,QLabel,QLineEdit,QMessageBox,QPushButton,QSpinBox,QTableWidget,
    QTableWidgetItem,QVBoxLayout,QWidget)
from .history import LOCAL_ZONE
from .schedule import display


class SchedulePanel(QWidget):
    focus_requested=Signal(str,int)
    reminders_changed=Signal(bool)
    schedule_changed=Signal(str,str)

    def __init__(self,schedule,reminders_enabled=True):
        super().__init__();self.schedule=schedule;self.setWindowTitle('待办与日程')
        layout=QVBoxLayout(self);top=QHBoxLayout()
        self.filter=QComboBox()
        for text,key in [('全部未完成','open'),('今天','today'),('近 7 天','week'),('无日期待办','undated'),('已完成','done')]:self.filter.addItem(text,key)
        self.filter.currentIndexChanged.connect(self.refresh_data);top.addWidget(self.filter)
        self.reminders=QCheckBox('允许日程到点提醒');self.reminders.setChecked(reminders_enabled)
        self.reminders.toggled.connect(self.reminders_changed);top.addWidget(self.reminders)
        refresh=QPushButton('刷新');refresh.clicked.connect(self.refresh_data);top.addWidget(refresh);layout.addLayout(top)
        add=QHBoxLayout();self.kind=QComboBox();self.kind.addItems(['待办','日程']);add.addWidget(self.kind)
        self.title_edit=QLineEdit();self.title_edit.setPlaceholderText('要做什么？');add.addWidget(self.title_edit,2)
        self.timed=QCheckBox('设置时间');self.timed.setChecked(False);add.addWidget(self.timed)
        self.when=QDateTimeEdit();self.when.setCalendarPopup(True);self.when.setDisplayFormat('yyyy-MM-dd HH:mm')
        self.when.setDateTime(QDateTime.currentDateTime().addSecs(3600));self.when.setEnabled(False)
        self.timed.toggled.connect(self.when.setEnabled);add.addWidget(self.when)
        self.minutes=QSpinBox();self.minutes.setRange(0,1440);self.minutes.setSuffix(' 分钟前');add.addWidget(self.minutes)
        self.kind.currentIndexChanged.connect(lambda i:self.minutes.setValue(15 if i else 0))
        self.repeat=QComboBox()
        for label,rule in [('不重复','none'),('每天','daily'),('每周','weekly')]:self.repeat.addItem(label,rule)
        add.addWidget(self.repeat)
        button=QPushButton('添加');button.clicked.connect(self.add_item);add.addWidget(button);layout.addLayout(add)
        self.table=QTableWidget(0,6);self.table.setHorizontalHeaderLabels(['类型','时间/截止','标题','提醒','重复','状态'])
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setStretchLastSection(True);layout.addWidget(self.table)
        actions=QHBoxLayout()
        for label,callback in [('标记完成 / 恢复',self.toggle_complete),('编辑',self.edit_selected),
                               ('送到专注面板',self.focus_selected),('删除',self.delete_selected)]:
            b=QPushButton(label);b.clicked.connect(callback);actions.addWidget(b)
        layout.addLayout(actions)
        note=QLabel('所有安排只保存在本机；明确要求设置定时提醒会自动保存，其他建议需点击卡片。')
        layout.addWidget(note);self.refresh_data()

    def selected(self):
        row=self.table.currentRow();cell=self.table.item(row,0) if row>=0 else None
        return self.schedule.item(cell.data(Qt.ItemDataRole.UserRole)) if cell else None

    def refresh_data(self,*args):
        key=self.filter.currentData();today=datetime.now(LOCAL_ZONE).date()
        if key=='today':rows=self.schedule.items(status='open',start_day=today.isoformat(),end_day=today.isoformat())
        elif key=='week':rows=self.schedule.items(status='open',start_day=today.isoformat(),end_day=(today+timedelta(days=6)).isoformat())
        elif key=='undated':rows=[r for r in self.schedule.items(status='open',kind='todo') if not r['due_at']]
        else:rows=self.schedule.items(status=key)
        self.table.setRowCount(len(rows))
        for n,r in enumerate(rows):
            values=('日程' if r['kind']=='event' else '待办',display(r['start_at'] or r['due_at']),r['title'],
                    str(r['remind_before_minutes'])+' 分钟前' if r['start_at'] or r['due_at'] else '—',
                    {'none':'不重复','daily':'每天','weekly':'每周'}[r['repeat_rule']],
                    '已完成' if r['status']=='done' else '未完成')
            for col,value in enumerate(values):
                cell=QTableWidgetItem(value);cell.setData(Qt.ItemDataRole.UserRole,r['id']);self.table.setItem(n,col,cell)
        self.table.resizeColumnsToContents()

    def add_item(self):
        kind='event' if self.kind.currentIndex() else 'todo'
        when=self.when.dateTime().toPython().replace(tzinfo=LOCAL_ZONE) if self.timed.isChecked() else None
        title=self.title_edit.text().strip()
        key=self.schedule.add(kind,title,start_at=when if kind=='event' else None,
            due_at=when if kind=='todo' else None,remind_before_minutes=self.minutes.value(),
            repeat_rule=self.repeat.currentData())
        if not key:QMessageBox.warning(self,'无法添加','请填写标题；日程还需要勾选并设置时间。');return
        self.title_edit.clear();self.refresh_data();self.schedule_changed.emit('add',title)

    def toggle_complete(self):
        r=self.selected()
        if r:
            if r['status']=='done':
                self.schedule.reopen(r['id']);action='reopen'
            else:
                self.schedule.complete(r['id']);action='complete'
            self.refresh_data();self.schedule_changed.emit(action,r['title'])

    def edit_selected(self):
        r=self.selected()
        if not r:return
        dialog=QDialog(self);dialog.setWindowTitle('编辑安排');form=QFormLayout(dialog)
        title=QLineEdit(r['title']);title.setMaxLength(80);form.addRow('标题',title)
        notes=QLineEdit(r['notes']);notes.setMaxLength(300);form.addRow('备注',notes)
        timed=QCheckBox('设置时间');timed.setChecked(bool(r['start_at'] or r['due_at']));form.addRow('',timed)
        when=QDateTimeEdit();when.setCalendarPopup(True);when.setDisplayFormat('yyyy-MM-dd HH:mm')
        if r['start_at'] or r['due_at']:
            when.setDateTime(datetime.fromisoformat(r['start_at'] or r['due_at']).astimezone(LOCAL_ZONE).replace(tzinfo=None))
        else:when.setDateTime(QDateTime.currentDateTime().addSecs(3600))
        when.setEnabled(timed.isChecked());timed.toggled.connect(when.setEnabled);form.addRow('开始 / 截止',when)
        end_timed=QCheckBox('设置结束时间');end_timed.setChecked(bool(r['end_at']))
        end_timed.setVisible(r['kind']=='event');form.addRow('',end_timed)
        end=QDateTimeEdit();end.setCalendarPopup(True);end.setDisplayFormat('yyyy-MM-dd HH:mm')
        end.setDateTime(datetime.fromisoformat(r['end_at']).astimezone(LOCAL_ZONE).replace(tzinfo=None)
                        if r['end_at'] else when.dateTime().addSecs(3600))
        end.setEnabled(end_timed.isChecked());end.setVisible(r['kind']=='event')
        end_timed.toggled.connect(end.setEnabled);form.addRow('结束',end)
        minutes=QSpinBox();minutes.setRange(0,1440);minutes.setValue(r['remind_before_minutes']);minutes.setSuffix(' 分钟前')
        form.addRow('提前提醒',minutes)
        repeat=QComboBox()
        for label,rule in [('不重复','none'),('每天','daily'),('每周','weekly')]:repeat.addItem(label,rule)
        repeat.setCurrentIndex({'none':0,'daily':1,'weekly':2}[r['repeat_rule']]);form.addRow('重复',repeat)
        buttons=QDialogButtonBox(QDialogButtonBox.StandardButton.Ok|QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept);buttons.rejected.connect(dialog.reject);form.addRow(buttons)
        if dialog.exec()!=QDialog.DialogCode.Accepted:return
        value=when.dateTime().toPython().replace(tzinfo=LOCAL_ZONE) if timed.isChecked() else None
        fields={'title':title.text(),'notes':notes.text(),'remind_before_minutes':minutes.value(),
                'repeat_rule':repeat.currentData(),
                'start_at':value if r['kind']=='event' else None,
                'end_at':end.dateTime().toPython().replace(tzinfo=LOCAL_ZONE) if r['kind']=='event' and end_timed.isChecked() else None,
                'due_at':value if r['kind']=='todo' else None}
        if not self.schedule.update(r['id'],**fields):QMessageBox.warning(self,'无法保存','标题或时间无效。')
        else:self.schedule_changed.emit('edit',title.text().strip())
        self.refresh_data()

    def focus_selected(self):
        r=self.selected()
        if r:self.focus_requested.emit(r['title'],25)

    def delete_selected(self):
        r=self.selected()
        if r and QMessageBox.question(self,'删除安排',f'删除“{r["title"]}”？',
            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
            self.schedule.delete(r['id']);self.refresh_data();self.schedule_changed.emit('delete',r['title'])
