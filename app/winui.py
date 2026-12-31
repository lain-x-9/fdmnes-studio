"""Native Windows controls and GDI. No browser engine or external GUI runtime."""
import ctypes as c
from ctypes import wintypes as w
import traceback
from pathlib import Path
u=c.WinDLL('user32');g=c.WinDLL('gdi32');k=c.WinDLL('kernel32');sh=c.WinDLL('shell32');cc=c.WinDLL('comctl32');cd=c.WinDLL('comdlg32')
P=c.c_void_p;I=c.c_int;U=c.c_uint;L=c.c_ssize_t;W=c.c_size_t;S=c.c_wchar_p
def api(lib,name,ret,*args):
    f=getattr(lib,name);f.restype=ret;f.argtypes=args;return f
CW=api(u,'CreateWindowExW',P,U,S,S,U,I,I,I,I,P,P,P,P)
DW=api(u,'DefWindowProcW',L,P,U,W,L)
SM=api(u,'SendMessageW',L,P,U,W,L)
api(u,'SetWindowTextW',I,P,S);api(u,'GetWindowTextLengthW',I,P);api(u,'GetWindowTextW',I,P,P,I)
api(u,'MoveWindow',I,P,I,I,I,I,I);api(u,'EnableWindow',I,P,I)
api(u,'IsWindowVisible',I,P);api(u,'ShowWindow',I,P,I);api(u,'DestroyWindow',I,P)
api(u,'GetClientRect',I,P,P);api(u,'InvalidateRect',I,P,P,I)
api(u,'FillRect',I,P,P,P);api(u,'SetFocus',P,P);api(u,'SetForegroundWindow',I,P)
api(u,'MessageBoxW',I,P,S,S,U);api(u,'PostQuitMessage',None,I)
api(u,'SetTimer',W,P,W,U,P);api(u,'KillTimer',I,P,W)
api(u,'GetMessageW',I,P,P,U,U);api(u,'TranslateMessage',I,P);api(u,'DispatchMessageW',L,P)
api(u,'IsDialogMessageW',I,P,P)
api(u,'LoadCursorW',P,P,P);api(u,'LoadIconW',P,P,P)
api(u,'GetSystemMetrics',I,I)
api(k,'GetModuleHandleW',P,S)
api(g,'CreateSolidBrush',P,U);api(g,'CreatePen',P,I,I,U)
api(g,'SelectObject',P,P,P);api(g,'DeleteObject',I,P)
api(g,'MoveToEx',I,P,I,I,P);api(g,'LineTo',I,P,I,I)
api(g,'SetBkMode',I,P,I);api(g,'SetTextColor',U,P,U);api(g,'SetBkColor',U,P,U)
api(g,'SetTextAlign',U,P,U);api(g,'TextOutW',I,P,I,I,S,I)
api(g,'CreateFontW',P,I,I,I,I,I,U,U,U,U,U,U,U,U,S)
api(sh,'DragAcceptFiles',None,P,I);api(sh,'DragQueryFileW',U,P,U,P,U);api(sh,'DragFinish',None,P)
api(cd,'GetOpenFileNameW',I,P);api(cd,'GetSaveFileNameW',I,P);api(cd,'CommDlgExtendedError',U)
class PAINT(c.Structure):
    _fields_=[('dc',P),('erase',I),('rect',w.RECT),('restore',I),('inc',I),('reserved',c.c_byte*32)]
api(u,'BeginPaint',P,P,P);api(u,'EndPaint',I,P,P)
api(u,'GetDC',P,P);api(u,'ReleaseDC',I,P,P)
api(g,'GetDeviceCaps',I,P,I)
WNDPROC=c.WINFUNCTYPE(L,P,U,W,L)
class WC(c.Structure):
    _fields_=[('style',U),('proc',WNDPROC),('cls',I),('win',I),('inst',P),('icon',P),('cursor',P),('brush',P),('menu',S),('name',S)]
api(u,'RegisterClassW',w.ATOM,P)
def rgb(s):return int(s[1:3],16)|int(s[3:5],16)<<8|int(s[5:7],16)<<16
BG='#f5f7fa';bg=g.CreateSolidBrush(rgb(BG))
cc.InitCommonControls()
inst=k.GetModuleHandleW(None)
screen=u.GetDC(None);dpi=g.GetDeviceCaps(screen,90);u.ReleaseDC(None,screen)
font=g.CreateFontW(-round(15*dpi/96),0,0,0,400,0,0,0,1,0,0,5,0,'Segoe UI')
plotfont=g.CreateFontW(-14,0,0,0,400,0,0,0,1,0,0,5,0,'Microsoft YaHei UI')
windows={};dialogs=[]
def file_dialog(hwnd,title,types,save,default):
    class Dialog(c.Structure):
        _fields_=[('size',w.DWORD),('owner',P),('instance',P),('filters',S),('custom',S),('customsize',w.DWORD),('index',w.DWORD),('file',P),('capacity',w.DWORD),('filename',P),('namelen',w.DWORD),('directory',S),('title',S),('flags',w.DWORD),('offset',w.WORD),('extension',w.WORD),('default',S),('data',L),('hook',P),('template',S),('reserved',P),('reserved2',w.DWORD),('exflags',w.DWORD)]
    buf=c.create_unicode_buffer(32768);buf.value=default
    d=Dialog();d.size=c.sizeof(d);d.owner=hwnd;d.file=c.addressof(buf);d.capacity=len(buf);d.title=title;d.index=1
    d.filters=''.join(a+'\0'+b.replace(' ',';')+'\0' for a,b in (types or [('所有文件','*.*')]))+'\0'
    d.flags=0x80000|0x800|0x8|0x4|(2 if save else 0x1000)
    if (cd.GetSaveFileNameW if save else cd.GetOpenFileNameW)(c.byref(d)):return buf.value
    if cd.CommDlgExtendedError():raise OSError('文件选择器打开失败')
    return ''

class Control:
    def __init__(self,h,kind='',fn=None,span=None):self.h=h;self.kind=kind;self.fn=fn;self.span=span;self.values=[];self.enabled=True
    def get(self):
        if self.kind=='combo':
            i=SM(self.h,0x147,0,0)
            return self.values[i] if 0<=i<len(self.values) else ''
        if self.kind=='check':return int(SM(self.h,0xf0,0,0)==1)
        if self.kind=='slider':
            lo,step,n=self.span;return lo+SM(self.h,0x400,0,0)*step
        buf=c.create_unicode_buffer(u.GetWindowTextLengthW(self.h)+1);u.GetWindowTextW(self.h,buf,len(buf));return buf.value
    def set(self,v):
        if self.kind=='combo':SM(self.h,0x14e,self.values.index(v) if v in self.values else -1,0)
        elif self.kind=='check':SM(self.h,0xf1,1 if int(v) else 0,0)
        elif self.kind=='slider':
            lo,step,n=self.span;SM(self.h,0x405,1,max(0,min(n,round((float(v)-lo)/step))))
        else:u.SetWindowTextW(self.h,str(v))
    def choices(self,vs):
        SM(self.h,0x14b,0,0);self.values=list(vs)
        for v in vs:
            st=c.create_unicode_buffer(v);SM(self.h,0x143,0,c.addressof(st))
        if vs:self.set(vs[0])
    def enable(self,on):
        if bool(on)!=self.enabled:
            self.enabled=bool(on);u.EnableWindow(self.h,int(on))
    def visible(self,on):
        if bool(u.IsWindowVisible(self.h))!=on:u.ShowWindow(self.h,5 if on else 0)
    def limits(self,lo,hi):
        step=self.span[1];n=round((hi-lo)/step)
        self.span=(lo,step,n);SM(self.h,0x408,1,n)
    def place(self,x,y,width,height):
        u.MoveWindow(self.h,int(x),int(y),max(1,int(width)),max(1,int(height if self.kind!='combo' else max(240,height))),1)

class Draw:
    def __init__(self,dc,x,y):self.dc=dc;self.x=x;self.y=y;g.SelectObject(dc,plotfont);g.SetBkMode(dc,1)
    def rect(self,x,y,wid,hei,color):
        r=w.RECT(int(self.x+x),int(self.y+y),int(self.x+x+wid),int(self.y+y+hei));br=g.CreateSolidBrush(rgb(color));u.FillRect(self.dc,c.byref(r),br);g.DeleteObject(br)
    def line(self,pts,color,width):
        if len(pts)<2:return
        pen=g.CreatePen(0,width,rgb(color));old=g.SelectObject(self.dc,pen);g.MoveToEx(self.dc,int(self.x+pts[0][0]),int(self.y+pts[0][1]),None)
        for x,y in pts[1:]:g.LineTo(self.dc,int(self.x+x),int(self.y+y))
        g.SelectObject(self.dc,old);g.DeleteObject(pen)
    def text(self,x,y,s,color,anchor):
        g.SetTextColor(self.dc,rgb(color));g.SetTextAlign(self.dc,{'left':0,'center':6,'right':2}[anchor]);g.TextOutW(self.dc,int(self.x+x),int(self.y+y-8),str(s),len(str(s)))

@WNDPROC
def proc(h,msg,wp,lp):
    obj=windows.get(h)
    if not obj:return DW(h,msg,wp,lp)
    try:
        if msg==0x111:
            ctrl=obj.controls.get(lp)
            if ctrl and ctrl.fn:
                code=(wp>>16)&65535
                if (ctrl.kind=='entry' and code==0x300) or (ctrl.kind=='combo' and code==1) or (ctrl.kind in ('button','check') and code==0):
                    ctrl.fn();return 0
        elif msg==0x114:
            ctrl=obj.controls.get(lp)
            if ctrl and ctrl.kind=='slider' and ctrl.fn:ctrl.fn();return 0
        elif msg==0x24 and not obj.owner:
            class MINMAX(c.Structure):
                _fields_=[('reserved',w.POINT),('maxsize',w.POINT),('maxpos',w.POINT),('mintrack',w.POINT),('maxtrack',w.POINT)]
            limits=c.cast(lp,c.POINTER(MINMAX)).contents;limits.mintrack.x=976;limits.mintrack.y=689;return 0
        elif msg==5 and obj.onresize and wp!=1:obj.onresize()
        elif msg==0x113:
            fn=obj.timers.pop(wp,None);u.KillTimer(h,wp)
            if fn:fn()
            return 0
        elif msg==0x233:
            paths=[]
            try:
                for i in range(sh.DragQueryFileW(wp,0xffffffff,None,0)):
                    n=sh.DragQueryFileW(wp,i,None,0);buf=c.create_unicode_buffer(n+1);sh.DragQueryFileW(wp,i,buf,n+1);paths.append(buf.value)
            finally:sh.DragFinish(wp)
            if obj.ondrop:
                for p in paths:obj.ondrop(p)
            return 0
        elif msg==0x138:g.SetTextColor(wp,rgb('#344355'));g.SetBkColor(wp,rgb(BG));return bg
        elif msg==0xf:
            p=PAINT();dc=u.BeginPaint(h,c.byref(p))
            try:
                if obj.chart:
                    x,y,ww,hh,fn=obj.chart;fn(Draw(dc,x,y),ww,hh)
            finally:u.EndPaint(h,c.byref(p))
            return 0
        elif msg==0x10:obj.close();return 0
        elif msg==2:
            windows.pop(h,None)
            if obj in dialogs:dialogs.remove(obj)
            if obj.owner:u.EnableWindow(obj.owner.h,1);u.SetForegroundWindow(obj.owner.h)
            else:u.PostQuitMessage(0)
            return 0
    except Exception as e:
        traceback.print_exc();obj.message(str(e),True)
    return DW(h,msg,wp,lp)
wc=WC(3,proc,0,0,inst,u.LoadIconW(None,32512),u.LoadCursorW(None,32512),bg,None,'FdmnesStudioNative')
if not u.RegisterClassW(c.byref(wc)):raise OSError('Cannot register native window')
class Window:
    def __init__(self,title,width,height,owner=None):
        self.owner=owner;self.onresize=None;self.onclose=None;self.ondrop=None;self.chart=None;self.controls={};self.timers={};self.counter=100
        self.h=CW(0,'FdmnesStudioNative',title,0x00cf0000|0x02000000 if owner is None else 0x00c80000|0x02000000,
                 max(0,(u.GetSystemMetrics(0)-width)//2),max(0,(u.GetSystemMetrics(1)-height)//2),width+16,height+39,owner.h if owner else None,None,inst,None)
        if not self.h:raise OSError('无法创建桌面窗口')
        windows[self.h]=self
        if owner:dialogs.append(self);u.EnableWindow(owner.h,0)
        else:sh.DragAcceptFiles(self.h,1)
        u.ShowWindow(self.h,5);u.SetForegroundWindow(self.h)
    def make(self,kind,cls,s,style,fn=None,ex=0):
        self.counter+=1
        h=CW(ex,cls,str(s),0x50000000|style,0,0,10,10,self.h,self.counter,inst,None)
        if not h:raise OSError('无法创建 '+cls)
        SM(h,0x30,font,1)
        ctrl=Control(h,kind,fn);self.controls[h]=ctrl;return ctrl
    def label(self,s):return self.make('label','STATIC',s,0x80)
    def button(self,s,fn):return self.make('button','BUTTON',s,0x10000,fn)
    def entry(self,s,fn=None):return self.make('entry','EDIT',s,0x10000|0x80,fn,0x200)
    def combo(self,vs,fn=None):
        v=self.make('combo','COMBOBOX','',0x10000|0x200000|3,fn);v.choices(vs);return v
    def check(self,s,on,fn=None):
        v=self.make('check','BUTTON',s,0x10000|3,fn);v.set(int(on));return v
    def slider(self,l,h,step,v,fn):
        a=self.make('slider','msctls_trackbar32','',0x10000|0x10,fn)
        n=round((h-l)/step);a.span=(l,step,n);SM(a.h,0x407,1,0);SM(a.h,0x408,1,n);a.set(v);return a
    def size(self):
        r=w.RECT();u.GetClientRect(self.h,c.byref(r));return r.right,r.bottom
    def plot(self,x,y,ww,hh,fn):
        self.chart=(x,y,ww,hh,fn);r=w.RECT(x,y,x+ww,y+hh);u.InvalidateRect(self.h,c.byref(r),0)
    def message(self,s,error=False):u.MessageBoxW(self.h,str(s),'FDMNES Studio',16 if error else 64)
    def confirm(self,s):return u.MessageBoxW(self.h,str(s),'FDMNES Studio',4|32)==6
    def file(self,title,types=None,save=False,default=''):return file_dialog(self.h,title,types,save,default)
    def after(self,ms,fn):
        self.counter+=1;self.timers[self.counter]=fn;u.SetTimer(self.h,self.counter,max(10,ms),None)
    def close(self):
        if self.onclose and self.onclose() is False:return
        u.DestroyWindow(self.h)
    def run(self):
        msg=w.MSG()
        while u.GetMessageW(c.byref(msg),None,0,0)>0:
            obj=dialogs[-1] if dialogs else self
            if not u.IsDialogMessageW(obj.h,c.byref(msg)):
                u.TranslateMessage(c.byref(msg));u.DispatchMessageW(c.byref(msg))
    def readonly(self,text):
        box=self.make('log','EDIT',text.replace('\r\n','\n').replace('\n','\r\n'),0x300000|0x800|0x80|0x40|4,None,0x200)
        SM(box.h,0xb1,-1,-1);SM(box.h,0xb6,0,65535)
        return box
