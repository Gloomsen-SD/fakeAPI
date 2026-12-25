import json, re, tkinter as tk
import tkinter.font as tkfont
from tkinter import ttk, messagebox, filedialog
from pathlib import Path
import customtkinter as ctk
from .server import APIS
from .manager import Manager, HOSTS, CODES, LIMIT
from . import web, LABEL

# System = classic Windows colours, Light = white with blue buttons, Dark
COLORS = ('BG','CARD','FIELD','LINE','BLUE','BTNTEXT','MUTED','TEXT')
THEMES = {'System': ('#f0f0f0','#ffffff','#ffffff','#adadad','#e1e1e1','#000000','#444444','#000000'),
          'Light':  ('#ffffff','#f5f8fc','#ffffff','#d6e0ee','#0067c0','#ffffff','#5f6b7a','#1b1b1b'),
          'Dark':   ('#202020','#2b2b2b','#1c1c1c','#4a4a4a','#3d3d3d','#f0f0f0','#b4b4b4','#f0f0f0')}
BG, CARD, FIELD, LINE, BLUE, BTNTEXT, MUTED, TEXT = THEMES['System']
GREEN, RED, OFF = '#1cb841', '#ca3c3c', '#8a8a8a'
ICO, PNG = web.ASSETS/'app.ico', web.ASSETS/'logo.png'

FIELDS = (('name','Name',100),('host','Host',110),('port','Port',55),('code','HTTP',72),('delay','Delay ms',55),('key','API-Key',80),('answer','Response',150),('every','Every N',48),('abort','Cut after',48))

def set_icon(window):
    if ICO.is_file():
        try: window.iconbitmap(str(ICO))
        except tk.TclError: pass

class Tooltip:
    def __init__(self, widget, text):
        self.tip = None
        widget.bind('<Enter>', lambda e: self.show(e, text)); widget.bind('<Leave>', self.hide)
    def show(self, e, text):
        self.hide(); self.tip = tk.Toplevel(); self.tip.overrideredirect(True); self.tip.geometry(f'+{e.x_root+12}+{e.y_root+12}')
        tk.Label(self.tip, text=text, bg=CARD, fg=TEXT, relief='solid', borderwidth=1, padx=6, pady=2).pack()
    def hide(self, e=None):
        if self.tip: self.tip.destroy(); self.tip = None
CODES = (200, 400, 401, 403, 404, 408, 429, 500, 502, 503, 504)

GROUPS = {'LLM': [('OpenAI Chat','/v1/chat/completions',r'v1/chat/completions$'),('Anthropic','/v1/messages',r'/v1/messages$'),('Gemini','/v1beta/models/{model}:generateContent',r'enerateContent$'),('Ollama','/api/chat',r'/api/chat$'),('OpenAI /v0','/v0/chat/completions',r'^/v0/'),('Embeddings','/v1/embeddings',r'embeddings$'),('LM Studio','/api/v1/..., /api/v0/...',r'^/api/v[01]/(models|chat|completions|embeddings)')],
    'TTS': [('OpenAI','/v1/audio/speech',r'audio/speech$'),('QwenTTS','/api/v1/services/aigc/multimodal-generation/generation',r'multimodal-generation'),('PiperTTS','/synthesize',r'^/(synthesize)?$'),('ElevenLabs','/v1/text-to-speech/{voice}',r'text-to-speech')],
    'IMG': [('OpenAI Images','/v1/images/generations',r'images/generations$'),('SD WebUI','/sdapi/v1/txt2img',r'txt2img$')]}

class GUI:
    def __init__(self,root):
        self.root=root; root.title(f'{{fake:api}} server {LABEL}'); root.configure(fg_color=BG); set_icon(root)
        self.m=Manager(); self.rows={}; self.requests={}; self.shown=None; self.was_full=False; self.full_size=None
        self.compact=tk.BooleanVar(value=True); self.theme=tk.StringVar(value='System'); self.filter=tk.StringVar()
        self.build(); self.build_menu(); self.build_rows(); self.apply_theme(); self.apply_view(); self.poll()
        root.protocol('WM_DELETE_WINDOW',self.close); root.after(300,self.fit)
    def button(self,parent,text,cmd,color=None,width=0,tip=None):
        color=color or BLUE
        b=ctk.CTkButton(parent,text=text,command=cmd,fg_color=color,hover_color=color if color in (GREEN,RED,OFF) else '#005a9e' if color==BLUE and self.theme.get()=='Light' else LINE,text_color='white' if color in (GREEN,RED,OFF) else BTNTEXT if color==BLUE else TEXT,border_width=1 if color==BLUE and self.theme.get()=='System' else 0,border_color=LINE,width=width or 110,height=30,corner_radius=2)
        if tip: b.configure(font=('Segoe UI Symbol',16)); Tooltip(b,tip)
        return b
    def logo(self,parent,size):
        font=tkfont.Font(family='Courier New',size=size,weight='bold')
        image=None
        if PNG.is_file():
            try:
                image=tk.PhotoImage(file=str(PNG))
            except tk.TclError: image=None
        words=[('server',MUTED)] if image else [('{',MUTED),('fake','#d32f2f'),(':api} server',MUTED)]
        left=image.width()+10 if image else 4
        height=max(font.metrics('linespace')+4,image.height() if image else 0)
        c=tk.Canvas(parent,bg=BG,highlightthickness=0,width=left+sum(font.measure(t) for t,_ in words)+4,height=height)
        if image: c.image=image; c.create_image(0,height//2,image=image,anchor='w')
        x=left
        for text,color in words:
            for dx in (0,1): c.create_text(x+dx,height//2,text=text,fill=color,font=font,anchor='w')
            x+=font.measure(text)
        return c
    def title(self,parent,text):
        ctk.CTkLabel(parent,text=text,font=('Segoe UI',18),anchor='w').pack(fill='x',pady=(14,4))
    def tree(self,parent,cols,widths,height):
        t=ttk.Treeview(parent,columns=cols,show='headings',height=height)
        for c,w in zip(cols,widths): t.heading(c,text=c,anchor='w'); t.column(c,width=w,anchor='w')
        t.pack(fill='x'); return t
    def build(self):
        self.head=ctk.CTkFrame(self.root,fg_color=BG); self.logo(self.head,20).pack(side='left')
        for text,cmd,color in [('Compact view',self.switch_compact,BLUE),('Webview',self.open_web,BLUE),('Stop all',self.stop_all,RED),('Start all',self.start_all,GREEN),('New Fake',self.add_dialog,BLUE)]: self.button(self.head,text,cmd,color).pack(side='right',padx=3)
        self.page=ctk.CTkScrollableFrame(self.root,fg_color=BG,corner_radius=0)
        self.title(self.page,'Servers'); self.table=ctk.CTkFrame(self.page,fg_color=CARD,corner_radius=0); self.table.pack(fill='x')
        self.title(self.page,'APIs'); self.apis={}
        for group,items in GROUPS.items():
            ctk.CTkLabel(self.page,text=group,anchor='w').pack(fill='x')
            self.apis[group]=self.tree(self.page,('API','Endpoint','Requests','Errors','Avg ms','Last'),(160,360,100,80,80,100),len(items))
        self.title(self.page,'Requests (type to filter)')
        ctk.CTkEntry(self.page,textvariable=self.filter,width=260,fg_color=FIELD,text_color=TEXT,border_color=LINE).pack(anchor='w',pady=(0,4))
        self.log_tree=self.tree(self.page,('Time','Server','Request','Status','Duration','Note'),(80,120,320,60,70,230),8)
        self.log_tree.bind('<<TreeviewSelect>>',self.detail)
        self.detail_box=ctk.CTkTextbox(self.page,height=160,fg_color=CARD,corner_radius=0,text_color=TEXT,state='disabled')
        self.detail_box.bind('<Button-1>',lambda e:self.detail_box.focus_set())
        self.mini=ctk.CTkFrame(self.root,fg_color=BG); self.logo(self.mini,16).pack(pady=(0,8))
        self.mini_rows=ctk.CTkFrame(self.mini,fg_color=CARD,corner_radius=0); self.mini_rows.pack(fill='x')
        row=ctk.CTkFrame(self.mini,fg_color=BG); row.pack(pady=(8,0))
        for text,cmd,tip,color in [('+',self.add_dialog,'Add fake API',BLUE),('▶',self.start_all,'Start all',GREEN),('■',self.stop_all,'Stop all',RED),('🌐',self.open_web,'Webview',BLUE),('⤢',self.switch_compact,'Full view',BLUE)]: self.button(row,text,cmd,color,40,tip).pack(side='left',padx=3)
    def build_rows(self):
        """Rebuild the rows of both views (after add, remove or profile load)."""
        for w in (*self.table.winfo_children(),*self.mini_rows.winfo_children()): w.destroy()
        self.rows={}
        for c,h in enumerate([f[1] for f in FIELDS]+['Tools','APIs','Status','Action']): ctk.CTkLabel(self.table,text=h,text_color=MUTED).grid(row=0,column=c,padx=2,sticky='w')
        for n,item in enumerate(self.m.state()):
            uid=item['id']; v={k:tk.StringVar() for k,_,_ in FIELDS}; v['tools']=tk.BooleanVar(); r=self.rows[uid]={'vars':v,'seen':None,'inputs':{},'on':None}
            for c,(k,_,w) in enumerate(FIELDS):
                if k in ('host','code'): x=ctk.CTkOptionMenu(self.table,variable=v[k],values=HOSTS if k=='host' else [str(x) for x in CODES],width=w,fg_color=FIELD,button_color=LINE,button_hover_color=LINE,text_color=TEXT,text_color_disabled=MUTED,dropdown_fg_color=CARD,dropdown_text_color=TEXT,dropdown_hover_color=LINE)
                else: x=ctk.CTkEntry(self.table,textvariable=v[k],width=w,fg_color=FIELD,text_color=TEXT,border_color=LINE)
                x.grid(row=n+1,column=c,padx=2,pady=3); r['inputs'][k]=x
            ctk.CTkSwitch(self.table,text='',variable=v['tools'],width=40).grid(row=n+1,column=9)
            r['apis']=self.button(self.table,'APIs',lambda u=uid:self.api_dialog(u),LINE,60); r['apis'].grid(row=n+1,column=10)
            r['status']=ctk.CTkLabel(self.table,width=62); r['status'].grid(row=n+1,column=11)
            act=ctk.CTkFrame(self.table,fg_color=CARD); act.grid(row=n+1,column=12,padx=2)
            r['power']=self.button(act,'OFF',lambda u=uid:self.toggle(u),OFF,44); r['power'].pack(side='left')
            for text,a,w,color in (('Apply','config',64,BLUE),('Clear','clear',52,BLUE),('−','remove',30,RED)): self.button(act,text,lambda a=a,u=uid:self.act(a,u),color,w).pack(side='left',padx=2)
            r['dot']=ctk.CTkLabel(self.mini_rows,text='●',width=24); r['dot'].grid(row=n,column=0,padx=(8,0),pady=3)
            ctk.CTkLabel(self.mini_rows,textvariable=v['name'],width=130,anchor='w').grid(row=n,column=1,padx=6)
            r['mini']=self.button(self.mini_rows,'⏻',lambda u=uid:self.toggle(u),OFF,40,'Server on/off'); r['mini'].grid(row=n,column=2,padx=2)
            self.button(self.mini_rows,'−',lambda u=uid:self.act('remove',u),LINE,30,'Remove').grid(row=n,column=3,padx=(2,8))
        self.sync()
    def sync(self):
        """Show the manager state, including changes made in the web UI."""
        data=self.m.state()
        if [i['id'] for i in data]!=list(self.rows): self.build_rows(); self.fit(); return
        for i in data:
            r=self.rows[i['id']]; cfg,on=i['cfg'],i['running']
            if cfg!=r['seen']:
                for k,var in r['vars'].items(): var.set(cfg[k] if k=='tools' else str(cfg[k]))
                r['seen']=cfg; r['apis'].configure(text=f"APIs {len(cfg['apis'])}")
            if on!=r['on']:
                r['on']=on; color=GREEN if on else OFF
                r['status'].configure(text='Running' if on else 'Stopped'); r['power'].configure(text='ON' if on else 'OFF',fg_color=color)
                r['mini'].configure(fg_color=color); r['dot'].configure(text_color=color)
                for k in ('name','host','port'): r['inputs'][k].configure(state='disabled' if on else 'normal')
    def act(self,action,uid=0,cfg=None):
        if action in ('config','start') and cfg is None and uid in self.rows: cfg={k:v.get() for k,v in self.rows[uid]['vars'].items()}
        error=self.m.call(action,uid,cfg); self.shown=None; self.sync()
        if error: messagebox.showerror('{fake:api} server',error)
        return error
    def toggle(self,uid): self.act('stop' if self.rows[uid]['on'] else 'start',uid)
    def start_all(self):
        for uid in list(self.rows):
            if not self.rows[uid]['on']: self.act('start',uid)
    def stop_all(self):
        for uid in list(self.rows): self.act('stop',uid)
    def checkboxes(self,parent,selected):
        everything=tk.BooleanVar(value=len(selected)==len(APIS)); boxes={k:tk.BooleanVar(value=k in selected) for k in APIS}
        ctk.CTkCheckBox(parent,text='All',variable=everything,command=lambda:[b.set(everything.get()) for b in boxes.values()]).grid(row=0,column=0,sticky='w',pady=3)
        for n,(k,label) in enumerate(APIS.items()): ctk.CTkCheckBox(parent,text=label,variable=boxes[k]).grid(row=1+n//2,column=n%2,sticky='w',padx=6,pady=3)
        return lambda:[k for k,b in boxes.items() if b.get()]
    def add_dialog(self):
        if len(self.rows)>=LIMIT: return messagebox.showinfo('{fake:api} server',f'At most {LIMIT} fake APIs.')
        d=self.m.default(); w=self.dialog('New fake API','420x470'); name,port=tk.StringVar(value=d['name']),tk.StringVar(value=str(d['port']))
        for label,var in (('Name',name),('Port',port)): ctk.CTkLabel(w,text=label).pack(pady=(8,0)); ctk.CTkEntry(w,textvariable=var,width=260).pack()
        box=ctk.CTkFrame(w,fg_color=CARD); box.pack(pady=10,padx=12); selected=self.checkboxes(box,d['apis'])
        def create():
            if not self.act('add',cfg={'name':name.get(),'port':port.get(),'apis':selected()}): w.destroy()
        self.button(w,'Create',create,GREEN).pack(pady=6)
    def api_dialog(self,uid):
        w=self.dialog('Simulated APIs','380x340'); box=ctk.CTkFrame(w,fg_color=CARD); box.pack(pady=12,padx=12); selected=self.checkboxes(box,self.m.find(uid)['cfg']['apis'])
        def apply():
            if not self.act('config',uid,{'apis':selected()}): w.destroy()
        self.button(w,'Apply',apply).pack(pady=6)
    def refresh(self):
        """Statistics and request list, same as the dashboard."""
        data=self.m.state()
        hist=sorted(((s['cfg']['name'],r) for s in data for r in s['history']),key=lambda x:x[1]['time'],reverse=True)
        counts=[x for s in data for x in s['requests']]
        state=(self.filter.get(),counts,[id(r) for _,r in hist])
        if state==self.shown: return
        self.shown=state
        for group,items in GROUPS.items():
            t=self.apis[group]; t.delete(*t.get_children())
            for name,path,rx in items:
                hit=[x for x in counts if re.search(rx,x['path'])]; h=[r for _,r in hist if re.search(rx,r['path'])]
                t.insert('','end',values=(name,path,sum(x['count'] for x in hit),sum(x['count'] for x in hit if x['status']>=400),round(sum(r['ms'] for r in h)/len(h)) if h else '–',h[0]['time'] if h else '–'))
        t=self.log_tree; selected=t.selection(); t.delete(*t.get_children()); self.requests={}
        q=self.filter.get().lower()
        for server,r in hist:
            if q not in f'{server} {r}'.lower(): continue
            iid=str(id(r)); self.requests[iid]=r
            t.insert('','end',iid=iid,tags=('err',) if r['status']>=400 else (),values=(r['time'],server,f"{r['method']} {r['path']}",r['status'],f"{r['ms']} ms",r['note']))
        if selected and selected[0] in self.requests: t.selection_set(selected[0])
    def detail(self,event=None):
        sel=self.log_tree.selection(); r=sel and self.requests.get(sel[0])
        if not r: return
        text=f"{r['method']} {r['path']} → {r['status']}\n\n{json.dumps(r['headers'],indent=2)}\n\nRequest:\n{r['body']}\n\nResponse:\n{r['response']}"
        if not self.detail_box.winfo_manager(): self.detail_box.pack(fill='x',pady=(4,10))
        if text!=self.detail_box.get('1.0','end-1c'):
            self.detail_box.configure(state='normal'); self.detail_box.delete('1.0','end'); self.detail_box.insert('1.0',text); self.detail_box.configure(state='disabled')
    def dialog(self,title,size):
        w=ctk.CTkToplevel(self.root); w.title(title); w.geometry(size); w.configure(fg_color=BG); w.transient(self.root)
        w.after(250,lambda:(set_icon(w),w.lift())); return w
    def help(self):
        w=self.dialog('Help and FAQ','660x560')
        t=tk.Text(w,wrap='word',bg=CARD,fg=TEXT,relief='flat',padx=18,pady=12,font=('Segoe UI',10)); sb=ctk.CTkScrollbar(w,command=t.yview); t.configure(yscrollcommand=sb.set); sb.pack(side='right',fill='y'); t.pack(fill='both',expand=True)
        t.tag_configure('h1',font=('Segoe UI',17,'bold'),spacing1=10,spacing3=6); t.tag_configure('h2',font=('Segoe UI',12,'bold'),spacing1=10,spacing3=3); t.tag_configure('li',lmargin1=12,lmargin2=26)
        t.tag_configure('b',font=('Segoe UI',10,'bold')); t.tag_configure('code',font=('Consolas',10),background=BG)
        for line in (Path(__file__).parent/'help.md').read_text(encoding='utf-8').splitlines():
            tag=()
            if line.startswith('## '): line,tag=line[3:],('h2',)
            elif line.startswith('# '): line,tag=line[2:],('h1',)
            elif line.startswith('- '): line,tag='•  '+line[2:],('li',)
            for piece in re.split(r'(\*\*.+?\*\*|`.+?`)',line):
                if piece.startswith('**'): t.insert('end',piece[2:-2],tag+('b',))
                elif piece.startswith('`'): t.insert('end',piece[1:-1],tag+('code',))
                else: t.insert('end',piece,tag)
            t.insert('end','\n',tag)
        t.configure(state='disabled')
    def about(self):
        w=self.dialog('About {fake:api} server','400x260'); self.logo(w,20).pack(pady=(24,10))
        ctk.CTkLabel(w,text=f'Version {LABEL} (beta)\nSimulates LLM, TTS and image APIs\nfor local testing.').pack()
        self.button(w,'Close',w.destroy).pack(pady=16)
    def link_dialog(self):
        w=self.dialog('Remote access','520x170'); link=web.url()
        ctk.CTkLabel(w,text='Remote access is ON. Link for other devices:' if web.REMOTE else 'Remote access is OFF. Link for this computer:').pack(pady=(18,6))
        e=ctk.CTkEntry(w,width=470); e.insert(0,link); e.pack()
        def copy(): self.root.clipboard_clear(); self.root.clipboard_append(link)
        self.button(w,'Copy link',copy).pack(pady=14)
    def build_menu(self):
        bar=tk.Menu(self.root)
        def menu(title,items):
            m=tk.Menu(bar,tearoff=0); bar.add_cascade(label=title,menu=m)
            for label,cmd,key in items: m.add_command(label=label,command=cmd,accelerator=key)
        menu('File',[('Load profile …',self.load,'Ctrl+O'),('Save profile …',self.save,'Ctrl+S'),('Exit',self.close,'')])
        menu('Server',[('Start all',self.start_all,'F5'),('Stop all',self.stop_all,'F6')])
        view=tk.Menu(bar,tearoff=0); bar.add_cascade(label='View',menu=view)
        view.add_command(label='Compact / full',command=self.switch_compact,accelerator='Ctrl+K'); view.add_separator()
        for name in ('System','Light','Dark'): view.add_radiobutton(label=f'{name} theme',value=name,variable=self.theme,command=self.change_theme)
        menu('Web',[('Open dashboard',self.open_web,'F9'),('Remote access on/off',self.toggle_remote,'')])
        menu('Help',[('Help and FAQ',self.help,'F1'),('About',self.about,'')])
        self.root.config(menu=bar)
        for key,cmd in [('<Control-o>',self.load),('<Control-s>',self.save),('<F1>',self.help),('<F5>',self.start_all),('<F6>',self.stop_all),('<F9>',self.open_web),('<Control-k>',self.switch_compact)]:
            self.root.bind(key,lambda e,c=cmd:c())
    def apply_theme(self):
        """Set the palette and rebuild all widgets; unsaved field edits are kept."""
        edits={u:{k:v.get() for k,v in r['vars'].items() if r['seen'] and str(v.get())!=str(r['seen'][k])} for u,r in self.rows.items()}
        globals().update(zip(COLORS,THEMES[self.theme.get()]))
        ctk.set_appearance_mode('dark' if self.theme.get()=='Dark' else 'light')
        self.root.configure(fg_color=BG)
        for w in (self.head,self.page,self.mini): w.destroy()
        self.build(); self.build_rows(); self.shown=None
        for u,values in edits.items():
            for k,value in values.items(): self.rows[u]['vars'][k].set(value)
        st=ttk.Style(); st.theme_use('clam')
        st.configure('Treeview',background=CARD,fieldbackground=CARD,foreground=TEXT,rowheight=26,bordercolor=LINE,lightcolor=LINE,darkcolor=LINE)
        st.configure('Treeview.Heading',background=BG,foreground=TEXT,relief='flat',bordercolor=LINE,lightcolor=LINE,darkcolor=LINE)
        st.map('Treeview.Heading',background=[('active',LINE)])
        for t in (*self.apis.values(),self.log_tree): t.tag_configure('err',foreground='#ff7b7b' if self.theme.get()=='Dark' else '#c62828')
    def change_theme(self):
        self.apply_theme(); self.was_full=False; self.apply_view()
    def switch_compact(self): self.compact.set(not self.compact.get()); self.apply_view()
    def apply_view(self):
        if self.was_full: self.full_size=(self.root.winfo_width(),self.root.winfo_height())
        for w in (self.head,self.page,self.mini): w.pack_forget()
        self.was_full=not self.compact.get()
        if self.was_full: self.head.pack(fill='x',padx=14,pady=10); self.page.pack(fill='both',expand=True,padx=8); self.shown=None
        else: self.mini.pack(padx=12,pady=12)
        self.fit()
    def fit(self):
        """Fit the window to its content, in physical pixels."""
        r=self.root; r.state('normal'); r.update_idletasks()
        sw,sh=r.winfo_screenwidth(),r.winfo_screenheight()-80
        if self.compact.get():
            w,h=max(r.winfo_reqwidth(),280),r.winfo_reqheight(); low=(w,h)
        else:
            w=max(self.head.winfo_reqwidth(),self.page.winfo_reqwidth())+50
            h=self.head.winfo_reqheight()+self.page.winfo_reqheight()+40; low=(min(w,sw),min(500,sh))
            if self.full_size: w,h=self.full_size
        tk.Wm.minsize(r,*low); tk.Wm.geometry(r,f'{min(w,sw)}x{min(h,sh)}')
    def fill(self):
        """Let the request list use any free height in the full view."""
        canvas=getattr(self.page,'_parent_canvas',None)
        if not canvas or canvas.winfo_height()<100: return
        rows=int(self.log_tree.cget('height')); new=max(8,rows+(canvas.winfo_height()-self.page.winfo_reqheight())//26)
        if new!=rows: self.log_tree.configure(height=new); self.root.update_idletasks()
        bar=self.page._scrollbar
        if self.page.winfo_reqheight()>canvas.winfo_height(): bar.grid()
        else: canvas.yview_moveto(0); bar.grid_remove()
    def open_web(self):
        if not web.running(): messagebox.showerror('Webview','The web dashboard is not running.')
        elif not web.is_open() or messagebox.askyesno('Webview','The dashboard is already open in your browser.\nOpen another tab anyway?',default='no'): web.open_browser()
    def toggle_remote(self):
        try: web.start(self.m,remote=not web.REMOTE); self.link_dialog()
        except OSError as e: messagebox.showerror('Webview',str(e))
    def save(self):
        p=filedialog.asksaveasfilename(defaultextension='.json',filetypes=[('JSON','*.json')])
        if p:
            try: Path(p).write_text(json.dumps([i['cfg'] for i in self.m.state()],indent=2,ensure_ascii=False),encoding='utf-8')
            except OSError as e: messagebox.showerror('Error',str(e))
    def load(self):
        p=filedialog.askopenfilename(filetypes=[('JSON','*.json')])
        if p:
            try: self.m.load(json.loads(Path(p).read_text(encoding='utf-8'))); self.sync()
            except (OSError,ValueError,KeyError,TypeError) as e: messagebox.showerror('Error',str(e))
    def poll(self):
        self.sync()
        if not self.compact.get(): self.refresh(); self.fill()
        self.root.after(500,self.poll)
    def close(self):
        for i in self.m.state(): self.m.call('stop',i['id'])
        self.root.destroy()

def main():
    ctk.set_appearance_mode('light')
    theme=ctk.ThemeManager.theme
    for k in ('CTkEntry','CTkButton','CTkOptionMenu'): theme[k]['corner_radius']=2
    theme['CTkEntry']['border_width']=1
    root=ctk.CTk()
    gui=GUI(root)
    try: web.start(gui.m)
    except OSError as e: messagebox.showwarning('Webview',str(e))
    root.mainloop()
if __name__=='__main__': main()
