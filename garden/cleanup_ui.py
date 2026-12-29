"""Storage preview and explicit confirmation for local diagnostic cleanup."""
import time
import tkinter as tk
from tkinter import messagebox, ttk

from . import cleanup
from .widgets import BLUE, INK, RoundButton


GROUPS = {
    'samples': ('局内截图和识别结果', '开局、结算、失败现场和调试截图，以及对应的识别文件'),
    'reports': ('登录和页面诊断', '账号切换、指南、返回登录等操作的截图和诊断结果'),
    'logs': ('动作日志', '局内点击、切换账号和返回登录的详细记录，排查问题时建议保留'),
}
AGES = {7:'7 天前', 30:'30 天前', 0:'全部时间'}


def format_size(size):
    for unit in ('B','KB','MB','GB','TB'):
        if size < 1024 or unit == 'TB':
            return f'{size:.0f} B' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024


class CleanupPage:
    def __init__(self, app, parent):
        self.app = app
        self.files = []
        self.scanned_at = 0
        self.selected = []
        self.days = tk.IntVar(parent,value=7)
        self.enabled = {}
        self.sizes = {}
        self.controls = []
        bar = tk.Frame(parent,bg='white')
        bar.pack(fill='x')
        tk.Label(bar,text='清理临时文件',font=('Microsoft YaHei UI',14,'bold'),
                 bg='white',fg=INK).pack(side='left')
        self.refresh = RoundButton(bar,'重新扫描',self.scan,width=112)
        self.refresh.pack(side='right')
        RoundButton(bar,'打开数据目录',app.open_data,width=130).pack(side='right',padx=8)
        tk.Label(parent,text='仅清理助手生成的临时文件。账号列表、身份绑定、设置和运行历史都会保留。',
                 bg='white',fg='#526C89').pack(anchor='w',pady=(3,12))
        line = tk.Frame(parent,bg='white')
        line.pack(fill='x',pady=(0,8))
        tk.Label(line,text='按最后修改时间',bg='white',fg=INK).pack(side='left',padx=(0,12))
        for value,label in AGES.items():
            radio = ttk.Radiobutton(line,text=label,value=value,variable=self.days,command=self.preview)
            radio.pack(side='left',padx=8)
            self.controls.append(radio)
        for key,(title,description) in GROUPS.items():
            tk.Frame(parent,bg='#E4EDF7',height=1).pack(fill='x')
            row = tk.Frame(parent,bg='white')
            row.pack(fill='x',pady=6)
            self.enabled[key] = tk.BooleanVar(parent,value=key!='logs')
            check = ttk.Checkbutton(row,text=title,variable=self.enabled[key],command=self.preview)
            self.controls.append(check)
            check.pack(anchor='w')
            self.sizes[key] = tk.Label(row,bg='white',fg=INK)
            self.sizes[key].place(relx=1,rely=.5,anchor='e')
            tk.Label(row,text=description,bg='white',fg='#647B95').pack(anchor='w',padx=26)
        summary = tk.Frame(parent,bg='#F0F6FD',padx=14,pady=9)
        summary.pack(fill='x',pady=(8,6))
        self.total = tk.Label(summary,bg='#F0F6FD',fg=BLUE,font=('Microsoft YaHei UI',11,'bold'))
        self.total.pack(side='left')
        self.delete = RoundButton(summary,'清理所选',self.confirm,primary=True,width=128)
        self.delete.pack(side='right')
        self.note = tk.Label(parent,bg='white',fg='#526C89',anchor='w')
        self.note.pack(fill='x')
        self.preview()

    def preview(self):
        self.selected = []
        for key in GROUPS:
            group = [item for item in self.files if item.group == key
                     and item.older_than(self.days.get(),self.scanned_at)]
            size = format_size(sum(item.size for item in group))
            self.sizes[key].configure(text=f'{len(group):,} 个文件  ·  {size}')
            if self.enabled[key].get():
                self.selected.extend(group)
        size = format_size(sum(item.size for item in self.selected))
        self.total.configure(text=f'已选 {len(self.selected):,} 个文件，预计释放 {size}')
        self.delete.configure(state='normal' if self.selected and not self.app.busy else 'disabled')

    def set_busy(self, busy):
        for control in [self.refresh,*self.controls]:
            control.configure(state='disabled' if busy else 'normal')
        if busy:
            self.delete.configure(state='disabled')
        else:
            self.preview()

    def scan(self, selected=()):
        if self.app.busy:
            return
        self.note.configure(text='正在清理所选文件…' if selected else '正在扫描本机临时文件…')
        self.files = []
        self.preview()
        def task():
            result = cleanup.remove_files(self.app.data,selected) if selected else None
            files,skipped = cleanup.scan(self.app.data)
            self.app.events.put(('cleanup',(files,skipped,result)))
        self.app.work(task,maintenance=True)

    def scanned(self, files, skipped, result):
        self.files = files
        self.scanned_at = time.time()
        self.preview()
        if result is not None:
            count,size,missed = result
            text = f'已删除 {count:,} 个文件，共 {format_size(size)}。'
            if missed:
                text += f' 已跳过 {missed} 个已变化、被占用或无法删除的文件。'
        elif not files:
            text = '没有找到可清理的临时文件。'
        else:
            text = f'全部时间共有 {len(files):,} 个文件，合计 {format_size(sum(f.size for f in files))}。'
        if skipped:
            text += f' 扫描时跳过了 {skipped} 个无法访问的位置。'
        self.note.configure(text=text)
        return text

    def confirm(self):
        if self.app.busy or not self.selected:
            return
        selected = tuple(self.selected)
        groups = {item.group for item in selected}
        names = '、'.join(title for key,(title,_) in GROUPS.items() if key in groups)
        size = format_size(sum(item.size for item in selected))
        prompt = (f'将永久删除 {len(selected):,} 个文件，共 {size}。\n\n'
                  f'时间范围为{AGES[self.days.get()]}，包括{names}。\n'
                  '文件不会进入回收站。账号、设置和运行历史都会保留。')
        if messagebox.askyesno('确认清理临时文件',prompt,parent=self.app,
                               icon='warning',default=messagebox.NO):
            self.scan(selected)
