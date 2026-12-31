import os
from pathlib import Path
ROOT=Path(__file__).resolve().parent
for key,sub in [('TCL_LIBRARY','tcl9.0'),('TK_LIBRARY','tk9.0')]:
    p=ROOT/'runtime/lib'/sub
    if p.exists():os.environ[key]=str(p)
if (ROOT/'fonts.conf').exists():
    os.environ['FONTCONFIG_FILE']=str(ROOT/'fonts.conf');os.environ['FONTCONFIG_PATH']=str(ROOT)
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
BG='#f5f7fa'

class Control:
    def __init__(self,w,var=None):self.w=w;self.var=var
    def get(self):return self.var.get() if self.var is not None else self.w.cget('text')
    def set(self,v):
        if self.var is not None:self.var.set(str(v))
        else:self.w.configure(text=str(v))
    def choices(self,vs):self.w.configure(values=vs);self.set(vs[0] if vs else '')
    def enable(self,on):
        try:self.w.state(['!disabled' if on else 'disabled'])
        except AttributeError:self.w.configure(state='normal' if on else 'disabled')
    def visible(self,on):
        if not on:self.w.place_forget()
    def limits(self,lo,hi):self.w.configure(from_=lo,to=hi)
    def place(self,x,y,w,h):self.w.place(x=int(x),y=int(y),width=max(1,int(w)),height=max(1,int(h)))

class Draw:
    def __init__(self,c):self.c=c
    def rect(self,x,y,w,h,color):self.c.create_rectangle(x,y,x+w,y+h,outline='',fill=color)
    def line(self,pts,color,width):self.c.create_line(*[v for p in pts for v in p],fill=color,width=width)
    def text(self,x,y,s,color,anchor):self.c.create_text(x,y,text=s,fill=color,font=('Noto Sans CJK SC',10),anchor={'center':'center','left':'w','right':'e'}[anchor])

class Window:
    def __init__(self,title,w,h,owner=None):
        self.owner=owner;self.root=tk.Toplevel(owner.root) if owner else tk.Tk()
        self.root.title(title);self.root.configure(bg=BG);self.root.geometry(f'{w}x{h}')
        if owner:self.root.transient(owner.root);self.root.resizable(False,False);self.root.grab_set()
        else:self.root.minsize(960,650)
        self.root.option_add('*Font',('Noto Sans CJK SC',10))
        st=ttk.Style(self.root);st.theme_use('clam');st.configure('TButton',padding=4,background='#ffffff',foreground='#344355',bordercolor='#c7d2df')
        st.map('TButton',background=[('active','#e7eef5'),('disabled','#e9edf2')])
        st.configure('TCombobox',padding=4)
        st.configure('TCheckbutton',background=BG,foreground='#344355')
        self.root.protocol('WM_DELETE_WINDOW',self.close)
        self.onclose=None;self.ondrop=None;self.onresize=None
        self.chart=None;self.drawfn=None
        self.root.bind('<Configure>',lambda e:self.onresize() if e.widget==self.root and self.onresize else None)
    def label(self,s):return Control(tk.Label(self.root,text=s,bg=BG,fg='#344355',anchor='w',justify='left'))
    def button(self,s,fn):return Control(ttk.Button(self.root,text=s,command=fn))
    def entry(self,s,fn=None):
        v=tk.StringVar(master=self.root,value=str(s));w=ttk.Entry(self.root,textvariable=v)
        if fn:
            w.bind('<KeyRelease>',lambda e:fn())
            w.bind('<Return>',lambda e:fn())
        return Control(w,v)
    def combo(self,vs,fn=None):
        v=tk.StringVar(master=self.root,value=vs[0] if vs else '')
        w=ttk.Combobox(self.root,textvariable=v,values=vs,state='readonly')
        if fn:w.bind('<<ComboboxSelected>>',lambda e:fn())
        return Control(w,v)
    def check(self,s,on,fn=None):
        v=tk.IntVar(master=self.root,value=int(on));w=ttk.Checkbutton(self.root,text=s,variable=v,command=fn)
        return Control(w,v)
    def slider(self,l,h,step,v,fn):
        var=tk.DoubleVar(master=self.root,value=v)
        w=tk.Scale(self.root,from_=l,to=h,resolution=step,orient='horizontal',showvalue=False,variable=var,bg=BG,troughcolor='#dfe6ed',activebackground='#008475',highlightthickness=0,command=lambda _:fn())
        c=Control(w,var);c.set=lambda val:var.set(float(val));c.enable=lambda on:w.config(state='normal' if on else 'disabled')
        return c
    def size(self):return self.root.winfo_width(),self.root.winfo_height()
    def plot(self,x,y,w,h,fn):
        if self.chart is None:
            self.chart=tk.Canvas(self.root,background='white',highlightthickness=1,highlightbackground='#d1d9e3')
        self.chart.place(x=x,y=y,width=w,height=h);self.drawfn=fn;self.chart.delete('all')
        fn(Draw(self.chart),w,h)
    def message(self,s,error=False):
        (messagebox.showerror if error else messagebox.showinfo)('FDMNES Studio',s,parent=self.root)
    def confirm(self,s):return messagebox.askyesno('FDMNES Studio',s,parent=self.root)
    def file(self,title,types=None,save=False,default=''):
        f=filedialog.asksaveasfilename if save else filedialog.askopenfilename
        kw=dict(title=title,parent=self.root,filetypes=types or [('所有文件','*')])
        if save:kw['initialfile']=default
        return f(**kw)
    def after(self,ms,fn):self.root.after(ms,fn)
    def close(self):
        if self.onclose and self.onclose() is False:return
        self.root.destroy()
    def run(self):self.root.mainloop()
    def readonly(self,text):
        frame=ttk.Frame(self.root)
        box=tk.Text(frame,wrap='none',font=('monospace',10))
        for axis,side,fill in [('y','right','y'),('x','bottom','x')]:
            bar=ttk.Scrollbar(frame,orient='vertical' if axis=='y' else 'horizontal',command=getattr(box,axis+'view'))
            box.configure(**{axis+'scrollcommand':bar.set});bar.pack(side=side,fill=fill)
        box.pack(expand=True,fill='both');box.insert('1.0',text);box.see('end');box.configure(state='disabled')
        return Control(frame)
