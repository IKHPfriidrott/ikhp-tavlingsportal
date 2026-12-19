#!/usr/bin/env python3
"""IKHP portal. Python 3.10+, no third-party packages."""
import os, json, sqlite3, secrets, hashlib, hmac, smtplib, ssl, threading
from datetime import datetime, timezone, date, timedelta
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from http.cookies import SimpleCookie
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import urlparse
import easyrecord as er
import webcalendar as wc
WEB_SOURCES=tuple(wc.SOURCES.values())
REVIEW_SOURCES=("EasyRecord",)+WEB_SOURCES

BASE=Path(__file__).resolve().parent
DB=os.environ.get("IKHP_DB",str(BASE/"portal.sqlite3"))
ADMIN=os.environ.get("IKHP_ADMIN_PASSWORD","")
CLUB=os.environ.get("IKHP_CLUB_PASSWORD","")
BANKGIRO=os.environ.get("IKHP_BANKGIRO","XXX-SSS")
SMTP_HOST=os.environ.get("SMTP_HOST","")
SMTP_PORT=int(os.environ.get("SMTP_PORT","587"))
SMTP_USER=os.environ.get("SMTP_USER","")
SMTP_PASSWORD=os.environ.get("SMTP_PASSWORD","")
SMTP_FROM=os.environ.get("SMTP_FROM","")
SMTP_SSL=os.environ.get("SMTP_SSL","false").lower()=="true"
PORT=int(os.environ.get("PORT","8080"))
sessions={}
login_attempts={}
lock=threading.Lock()
TEST_MODE=True
SESSION_LIFETIME=timedelta(hours=8)
def hash_pw(password,salt=None):
    salt=salt or secrets.token_bytes(16)
    return salt.hex()+":"+hashlib.pbkdf2_hmac("sha256",password.encode(),salt,260000).hex()
def verify(password,stored):
    try:
        salt,expected=stored.split(":")
        actual=hash_pw(password,bytes.fromhex(salt)).split(":")[1]
        return hmac.compare_digest(actual,expected)
    except (ValueError,TypeError):return False
def connect():
    c=sqlite3.connect(DB,timeout=20)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    return c
def public_settings(c):
    defaults={"youth_limit":"350","senior_limit":"280","bankgiro":BANKGIRO if BANKGIRO!="XXX-SSS" else "",
              "reimbursement_url":"https://www.ikhp.se/foreningen/ersattningsblankett/"}
    for key in defaults:
        row=c.execute("SELECT value FROM settings WHERE key=?",("policy_"+key,)).fetchone()
        if row:defaults[key]=row["value"]
    return dict(defaults,youth_limit=int(defaults["youth_limit"]),senior_limit=int(defaults["senior_limit"]))
def save_settings(c,data):
    import re
    vals={}
    for key in ("youth_limit","senior_limit"):
        v=data.get(key)
        if type(v)!=int or not 0<=v<=100000:raise ValueError("Ange heltalsbelopp mellan 0 och 100 000 kr")
        vals[key]=str(v)
    bg=data.get("bankgiro","")
    if not isinstance(bg,str):raise ValueError("Ogiltigt bankgiro")
    bg=bg.strip()
    if bg and not re.fullmatch(r"[0-9]{3,4}-[0-9]{4}",bg):raise ValueError("Ange bankgiro som 123-4567 eller 1234-5678, eller lämna tomt")
    vals["bankgiro"]=bg
    url=data.get("reimbursement_url","")
    if not isinstance(url,str) or len(url)>2048 or any(x.isspace() for x in url):raise ValueError("Ogiltig länk till ersättningsblanketten")
    u=urlparse(url)
    if u.scheme!="https" or not u.hostname or u.username or u.password:raise ValueError("Ange en giltig HTTPS-länk till ersättningsblanketten")
    vals["reimbursement_url"]=url
    password=data.get("new_club_password","")
    if not isinstance(password,str) or len(password)>128 or (password and (len(password)<8 or not password.strip())):
        raise ValueError("Nytt anmälningslösenord måste ha 8–128 tecken, eller lämnas tomt")
    for key,val in vals.items():c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",("policy_"+key,val))
    if password:c.execute("INSERT OR REPLACE INTO settings VALUES('club_hash',?)",(hash_pw(password),))
    return public_settings(c)
def senior_class(name):
    return {"KVINNOR":"KS","MÄN":"MS","KS":"KS","MS":"MS"}.get(str(name).strip().upper(),"")
def init():
    Path(DB).parent.mkdir(parents=True,exist_ok=True)
    with connect() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS competitions(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,date TEXT NOT NULL,regular_deadline TEXT NOT NULL,final_deadline TEXT NOT NULL,url TEXT DEFAULT '',published INTEGER DEFAULT 0,source TEXT DEFAULT 'Manuell',classes TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS registrations(id INTEGER PRIMARY KEY AUTOINCREMENT,competition_id INTEGER NOT NULL,name TEXT NOT NULL,birth_year INTEGER NOT NULL,gender TEXT NOT NULL,email TEXT NOT NULL,class_name TEXT NOT NULL,events TEXT NOT NULL,regular_total INTEGER NOT NULL,late_surcharge INTEGER NOT NULL,total INTEGER NOT NULL,created_at TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'pending',external_reference TEXT DEFAULT '',email_status TEXT DEFAULT 'pending',email_error TEXT DEFAULT '',FOREIGN KEY(competition_id) REFERENCES competitions(id));
        CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT,registration_id INTEGER NOT NULL,action TEXT NOT NULL,created_at TEXT NOT NULL,FOREIGN KEY(registration_id) REFERENCES registrations(id));
        """)
        er.migrate(c)
        wc.migrate(c)
        competition_columns={row["name"] for row in c.execute("PRAGMA table_info(competitions)")}
        if "self_registration" not in competition_columns:
            c.execute("ALTER TABLE competitions ADD COLUMN self_registration INTEGER NOT NULL DEFAULT 0")
        columns={row["name"] for row in c.execute("PRAGMA table_info(registrations)")}
        if "other_info" not in columns:
            c.execute("ALTER TABLE registrations ADD COLUMN other_info TEXT NOT NULL DEFAULT ''")
        if not c.execute("SELECT 1 FROM settings WHERE key='club_hash'").fetchone():
            c.execute("INSERT INTO settings VALUES('club_hash',?)",(hash_pw(CLUB),))
        if not c.execute("SELECT 1 FROM competitions").fetchone():
            demo_competitions=[
                ("Junespelen – DEMO","2027-06-13","2027-06-01","2027-06-08","",1,[
                    {"name":"F15","gender":"F","age":15,"events":[{"name":"100 m","fee":100,"late_fee":200},{"name":"Längd","fee":100,"late_fee":200},{"name":"Kula","fee":100,"late_fee":200}]},
                    {"name":"P15","gender":"P","age":15,"events":[{"name":"100 m","fee":100,"late_fee":200},{"name":"200 m","fee":100,"late_fee":200}]},
                    {"name":"F14","gender":"F","age":14,"events":[{"name":"Höjd","fee":100,"late_fee":200},{"name":"Längd","fee":100,"late_fee":200}]}
                ]),
                ("IKHP Sommarspel – DEMO","2027-06-27","2027-06-18","2027-06-23","",1,[
                    {"name":"F13","gender":"F","age":13,"events":[{"name":"60 m","fee":90,"late_fee":180},{"name":"Längd","fee":90,"late_fee":180}]},
                    {"name":"P13","gender":"P","age":13,"events":[{"name":"60 m","fee":90,"late_fee":180},{"name":"Längd","fee":90,"late_fee":180}]}
                ])
            ]
            ids=[]
            for name,day,regular,deadline,url,published,classes in demo_competitions:
                cur=c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,url,published,classes,source) VALUES(?,?,?,?,?,?,?,?)",
                              (name,day,regular,deadline,url,published,json.dumps(classes,ensure_ascii=False),"Demodata"))
                ids.append(cur.lastrowid)
            demo_entries=[
                (ids[0],"Anna Testperson",2012,"F","anna@example.invalid","F15",["100 m","Längd"],200,"pending"),
                (ids[0],"Erik Exempel",2012,"P","erik@example.invalid","P15",["200 m"],100,"confirmed"),
                (ids[1],"Sara Test",2014,"F","sara@example.invalid","F13",["60 m"],90,"pending")
            ]
            for cid,name,birth,gender,email,cl,events,fee,status in demo_entries:
                c.execute("""INSERT INTO registrations
                (competition_id,name,birth_year,gender,email,class_name,events,regular_total,late_surcharge,total,created_at,status,email_status)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (cid,name,birth,gender,email,cl,json.dumps(events,ensure_ascii=False),fee,0,fee,now(),status,"demo"))
def now():return datetime.now(timezone.utc).isoformat()
def deadline_now():
    return datetime.now(timezone.utc)
def deadline_info(comp, instant=None):
    """Use absolute 24 hours, including when Sweden changes clocks."""
    instant=instant or deadline_now()
    row=dict(comp)
    meta=row.get("easy_meta",{})
    if isinstance(meta,str):meta=json.loads(meta)
    def parse(value, exact):
        if not value:return None
        try:
            dt=er.moment(value) if exact else datetime.combine(date.fromisoformat(value),datetime.strptime("23:59:59","%H:%M:%S").time())
            return dt.replace(tzinfo=er.TZ).astimezone(timezone.utc)
        except (ValueError,TypeError):return None
    easy=row.get("source") in REVIEW_SOURCES
    ordinary=parse(meta.get("lastOrdinaryEntry") if easy else row.get("regular_deadline"),easy)
    final=parse((meta.get("lastLateEntry") or (meta.get("lastOrdinaryEntry") if row.get("source")=="EasyRecord" else None)) if easy else row.get("final_deadline"),easy)
    internal=ordinary-timedelta(hours=24) if ordinary else None
    status="self" if row.get("self_registration") else "unknown" if not internal else "closed" if instant>=internal else "open"
    if status=="open" and row.get("source") in WEB_SOURCES:
        classes=row.get("classes",[])
        if isinstance(classes,str):classes=json.loads(classes)
        if not any(type(e.get("fee")) is int and e["fee"]>=0 for cl in classes for e in cl["events"]):status="unknown"
    def label(value):return value.astimezone(er.TZ).strftime("%Y-%m-%d kl. %H:%M:%S") if value else None
    return {"ordinary_label":label(ordinary),"final_label":label(final),"internal_label":label(internal),
            "internal_epoch":int(internal.timestamp()*1000) if internal else None,
            "final_epoch":int(final.timestamp()*1000) if final else None,
            "server_epoch":int(instant.timestamp()*1000),"internal_status":status,
            "entry_url":er.link(meta.get("urlEntry")) or er.link(row.get("url"))}
def event_info(comp,cl,chosen):
    byname={e['name']:e for e in cl['events']}
    if not chosen or len(set(chosen))!=len(chosen) or any(x not in byname for x in chosen):raise ValueError("Välj giltiga grenar")
    if comp["source"]=="EasyRecord":
        meta=json.loads(comp["easy_meta"]); at=er.local_now()
        if not comp["location_verified"] or meta.get("issue"):raise ValueError("Tävlingen behöver granskas av administratören")
        start=er.moment(meta.get("entryOpenFrom")); end=er.moment(meta.get("lastLateEntry") or meta.get("lastOrdinaryEntry"))
        if not end or at>end or (start and at<start) or meta.get("entryStatus")=="closed" or (meta.get("entryStatus")=="notOpen" and not start):raise ValueError("Anmälan är inte öppen")
        totals=[]
        for x in chosen:
            e=byname[x]; f=er.fee_at(e,at)
            if e.get("full") or e.get("relay") or f is None:raise ValueError("Grenen är full, en stafett eller saknar giltig avgift")
            totals.append(f)
        return tuple(sum(f[i] for f in totals) for i in range(3))
    if comp["source"] in WEB_SOURCES:
        if not comp["location_verified"]:raise ValueError("Tävlingsplatsen måste verifieras")
        if any(type(byname[x].get("fee")) is not int or byname[x]["fee"]<0 for x in chosen):raise ValueError("Avgift saknas eller är ogiltig")
        total=sum(byname[x]["fee"] for x in chosen)
        return total,0,total
    late=date.today()>date.fromisoformat(comp["regular_deadline"])
    if date.today()>date.fromisoformat(comp["final_deadline"]):raise ValueError("Sista anmälningsdag har passerat")
    regular=sum(int(byname[x]["fee"]) for x in chosen)
    surcharge=sum(max(0,int(byname[x].get("late_fee",byname[x]["fee"]))-int(byname[x]["fee"])) for x in chosen) if late else 0
    return regular,surcharge,regular+surcharge
def send_mail(reg,comp):
    if TEST_MODE:
        raise RuntimeError("Testläge: e-postutskick är avstängt")
    if not SMTP_HOST or not SMTP_FROM:raise RuntimeError("SMTP är inte konfigurerad")
    msg=EmailMessage()
    msg["From"]=SMTP_FROM
    msg["To"]=reg["email"]
    msg["Subject"]="Bekräftelse på tävlingsanmälan – IKHP Huskvarna"
    lines=["Hej!","", "Din anmälan har registrerats i IKHP:s anmälningsportal.",
           f"Tävling: {comp['name']}",f"Tävlingsdatum: {comp['date']}",
           f"Deltagare: {reg['name']}",f"Klass: {reg['class_name']}",
           f"Grenar: {', '.join(json.loads(reg['events']))}",
           f"Ordinarie anmälningsavgift: {reg['regular_total']} kr",
           f"Efteranmälningsavgift: {reg['late_surcharge']} kr",
           f"Total anmälningsavgift: {reg['total']} kr","",
           "IKHP står för ordinarie anmälningsavgift."]
    with connect() as c:policy=public_settings(c)
    lines+=[f"Ordinarie avgift ersätts enligt klubbens regelverk (upp till {policy['youth_limit']} kr för ungdomar/juniorer och {policy['senior_limit']} kr för seniorer per dag och tävling)."]
    if reg["late_surcharge"]:
        bank=policy["bankgiro"] or "enligt instruktion från IKHP"
        lines+=["",f"IKHP står för ordinarie avgift. Efteranmälningsavgiften på {reg['late_surcharge']} kr ska betalas in till IKHP:s bankgiro {bank}. Ange efteranmälan + namn på inbetalningen."]
    lines+=["","Anmälan är mottagen av IKHP men ännu inte nödvändigtvis registrerad hos tävlingsarrangören.","","IKHP Huskvarna Friidrott"]
    msg.set_content("\n".join(lines))
    if SMTP_SSL:
        with smtplib.SMTP_SSL(SMTP_HOST,SMTP_PORT,timeout=15,context=ssl.create_default_context()) as smtp:
            if SMTP_USER:smtp.login(SMTP_USER,SMTP_PASSWORD)
            smtp.send_message(msg)
    else:
        with smtplib.SMTP(SMTP_HOST,SMTP_PORT,timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            if SMTP_USER:smtp.login(SMTP_USER,SMTP_PASSWORD)
            smtp.send_message(msg)
def competition_public(c):
    d=dict(c);d["classes"]=json.loads(d["classes"])
    d["easy_meta"]=json.loads(d.get("easy_meta","{}"))
    d.update(deadline_info(d))
    if d["source"]=="EasyRecord":
        for cl in d["classes"]:
            for e in cl["events"]:
                f=er.fee_at(e,er.local_now())
                e["available"]=bool(f is not None and not e["full"] and not e["relay"])
                if f is not None:e["fee"],e["surcharge"],e["current_fee"]=f
    if d["source"] in WEB_SOURCES:
        for cl in d["classes"]:
            for e in cl["events"]:
                e["available"]=type(e.get("fee")) is int and e["fee"]>=0
                e["current_fee"]=e.get("fee")
                e["surcharge"]=0
    return d
def validate_competition_classes(classes):
    if not isinstance(classes,list) or not classes:raise ValueError("Minst en klass krävs")
    seen=set()
    for cl in classes:
        name=str(cl.get("name","")).strip()
        upper=name.upper()
        if not name or upper in seen:raise ValueError("Ogiltig eller dubblerad klass")
        seen.add(upper)
        senior=senior_class(name)
        expected="P" if senior=="MS" else "F" if senior=="KS" else None
        if cl.get("gender") not in ("F","P") or (expected and cl["gender"]!=expected):
            raise ValueError("MS måste vara pojke/man och KS flicka/kvinna")
        if expected:
            if cl.get("age") not in (None,""):
                raise ValueError("Lämna klassålder tom för MS och KS")
            cl["age"]=None
        else:
            try:age=int(cl.get("age"))
            except (TypeError,ValueError):raise ValueError("Ange klassålder för övriga klasser")
            if not 1<=age<=120:raise ValueError("Ogiltig klassålder")
            cl["age"]=age
        events=cl.get("events")
        if not isinstance(events,list) or not events:raise ValueError("Alla klasser måste ha minst en gren")
        event_names=set()
        for ev in events:
            en=str(ev.get("name","")).strip()
            try:fee=int(ev.get("fee"));late=int(ev.get("late_fee"))
            except (TypeError,ValueError):raise ValueError("Ogiltig anmälningsavgift")
            if not en or en in event_names or fee<0 or late<fee:raise ValueError("Kontrollera gren och avgifter")
            event_names.add(en)

def valid_class(cl, gender, birth, year, classes=None):
    """Under 20: all offered classes >= age through 22.
    Ages 20–22: nearest offered class >= age, max 22.
    Ages 23–34: offered classes from 23 through own age.
    Ages 35+: offered classes up to own age.
    MS/KS: always permitted for matching gender.
    """
    name=senior_class(cl.get("name",""))
    expected="F" if name=="KS" else "P" if name=="MS" else cl.get("gender")
    if expected!=gender or cl.get("gender")!=gender:return False
    if year-birth<0:return False
    if name in ("KS","MS"):return True
    try:target=int(cl.get("age",0))
    except (ValueError,TypeError):return False
    if target<1:return False
    age=year-birth
    if age<20:return age<=target<=22
    if age>=35:return target<=age
    if age>=23:return 23<=target<=age
    available=[]
    for item in (classes or [cl]):
        if item.get("gender")!=gender or senior_class(item.get("name","")):continue
        try:n=int(item.get("age",0))
        except (ValueError,TypeError):continue
        if age<=n<=22:available.append(n)
    return bool(available) and target==min(available)

class Handler(BaseHTTPRequestHandler):
    def json(self,code,obj):
        b=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code);self.send_header("Content-Type","application/json; charset=utf-8")
        self.send_header("Cache-Control","no-store");self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b)
    def body(self):
        size=int(self.headers.get("Content-Length","0"))
        if size>200000:raise ValueError("För stor förfrågan")
        return json.loads(self.rfile.read(size) or b"{}")
    def token(self):
        cookie=SimpleCookie()
        try:cookie.load(self.headers.get("Cookie",""))
        except Exception:return ""
        return cookie.get("ikhp_session").value if "ikhp_session" in cookie else ""
    def admin(self):
        token=self.token()
        with lock:
            expiry=sessions.get(token)
            if expiry is None:return False
            if datetime.now(timezone.utc)>expiry:
                sessions.pop(token,None)
                return False
            return True
    def require_admin(self):
        if not self.admin():self.json(403,{"error":"Administratörsinloggning krävs"});return False
        return True
    def do_GET(self):
        p=urlparse(self.path).path
        if p=="/health":return self.json(200,{"ok":True,"test_mode":True})
        if p=="/":
            b=(BASE/"index.html").read_bytes()
            self.send_response(200);self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Length",str(len(b)));self.end_headers();self.wfile.write(b);return
        if p=="/api/me":return self.json(200,{"admin":self.admin(),"smtp_ready":False,"external_ready":False,"test_mode":True})
        if p in ("/api/settings","/api/admin/settings"):
            if p.startswith("/api/admin/") and not self.require_admin():return
            with connect() as c:return self.json(200,public_settings(c))
        if p=="/api/competitions":
            with connect() as c:
                rows=c.execute("SELECT * FROM competitions WHERE published=1 AND excluded_at IS NULL AND (source NOT IN ('EasyRecord','Track & Field','WebAthletics','Roster Athletics (webb)') OR location_verified=1) ORDER BY date").fetchall()
            return self.json(200,[competition_public(x) for x in rows])
        if p.startswith("/api/public-entries/"):
            try:cid=int(p.rsplit("/",1)[1])
            except ValueError:return self.json(400,{"error":"Ogiltigt id"})
            with connect() as c:
                if not c.execute("SELECT 1 FROM competitions WHERE id=? AND excluded_at IS NULL",(cid,)).fetchone():return self.json(404,{"error":"Tävlingen finns inte i listan"})
                rows=c.execute("SELECT name,class_name,events,other_info FROM registrations WHERE competition_id=? ORDER BY created_at",(cid,)).fetchall()
            return self.json(200,[dict(name=r["name"],class_name=r["class_name"],events=json.loads(r["events"]),other_info=r["other_info"]) for r in rows])
        if p=="/api/admin/webcalendar/status":
            if not self.require_admin():return
            with connect() as c:
                result={}
                for key in wc.SOURCES:
                    row=c.execute("SELECT value FROM settings WHERE key=?",(key+"_html_last_success",)).fetchone()
                    result[key]=dict(wc.STATE[key],enabled=wc.enabled(key),last_success=row["value"] if row else None)
            return self.json(200,result)
        if p=="/api/admin/easyrecord/status":
            if not self.require_admin():return
            with connect() as c:r=c.execute("SELECT value FROM settings WHERE key='easyrecord_last_success'").fetchone()
            return self.json(200,dict(er.STATE,configured=er.configured(),last_success=r["value"] if r else None,window=er.import_window()))
        if p=="/api/admin/competitions":
            if not self.require_admin():return
            today=er.local_now().date().isoformat()
            with connect() as c:
                rows=c.execute("""SELECT * FROM competitions WHERE excluded_at IS NULL
                    ORDER BY CASE WHEN date>=? THEN 0 ELSE 1 END,
                    CASE WHEN date>=? THEN date END ASC,
                    CASE WHEN date<? THEN date END DESC, name COLLATE NOCASE, id""",(today,today,today)).fetchall()
            return self.json(200,[competition_public(x) for x in rows])
        if p=="/api/admin/registrations":
            if not self.require_admin():return
            with connect() as c:
                rows=c.execute("""SELECT r.*,c.name AS competition_name,c.date AS competition_date
                 FROM registrations r JOIN competitions c ON c.id=r.competition_id ORDER BY r.created_at DESC""").fetchall()
            return self.json(200,[dict(dict(x),events=json.loads(x["events"])) for x in rows])
        return self.json(404,{"error":"Sidan finns inte"})
    def do_POST(self):
        p=urlparse(self.path).path
        # Basic same-origin check for browser requests.
        origin=self.headers.get("Origin","")
        if origin:
            parsed=urlparse(origin)
            if parsed.netloc!=self.headers.get("Host","") or parsed.scheme not in ("https","http"):
                return self.json(403,{"error":"Otillåtet ursprung"})
        try:
            data=self.body()
            if p=="/api/login":
                if not ADMIN:return self.json(503,{"error":"Administratörslösenord saknas i serverkonfigurationen"})
                ip=self.client_address[0]
                with lock:
                    recent=[t for t in login_attempts.get(ip,[]) if (datetime.now(timezone.utc)-t).total_seconds()<900]
                    login_attempts[ip]=recent
                    if len(recent)>=8:return self.json(429,{"error":"För många inloggningsförsök. Försök senare."})
                if not hmac.compare_digest(str(data.get("password","")),ADMIN):
                    with lock:login_attempts[ip].append(datetime.now(timezone.utc))
                    return self.json(401,{"error":"Fel lösenord"})
                token=secrets.token_urlsafe(32)
                with lock:
                    sessions[token]=datetime.now(timezone.utc)+SESSION_LIFETIME
                    login_attempts.pop(ip,None)
                self.send_response(200);self.send_header("Set-Cookie",f"ikhp_session={token}; HttpOnly; SameSite=Strict; Path=/"+("; Secure" if os.environ.get("IKHP_HTTPS")=="1" else ""))
                self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"ok":true}');return
            if p=="/api/logout":
                with lock:sessions.pop(self.token(),None)
                self.send_response(200);self.send_header("Set-Cookie","ikhp_session=; Max-Age=0; HttpOnly; SameSite=Strict; Path=/")
                self.send_header("Content-Type","application/json");self.end_headers();self.wfile.write(b'{"ok":true}');return
            if p=="/api/admin/settings":
                if not self.require_admin():return
                with connect() as c:result=save_settings(c,data)
                return self.json(200,result)
            if p=="/api/register":
                cid=int(data["competition_id"]);name=str(data["name"]).strip();email=str(data["email"]).strip()
                birth=int(data["birth_year"]);gender=str(data["gender"]);klass=str(data["class_name"])
                events=data["events"];other_info=str(data.get("other_info","")).strip();password=str(data.get("club_password",""))
                if len(other_info)>1000:raise ValueError("Övrigt får innehålla högst 1000 tecken")
                if not data.get("publication_ack"):raise ValueError("Bekräfta att namn, klass, grenar och Övrigt visas offentligt")
                if not name or len(name)>120 or "@" not in email or len(email)>254 or not 1900<=birth<=date.today().year or gender not in ("F","P"):raise ValueError("Kontrollera deltagaruppgifterna")
                with connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    stored=c.execute("SELECT value FROM settings WHERE key='club_hash'").fetchone()["value"]
                    if not verify(password,stored):return self.json(403,{"error":"Felaktigt klubb-lösenord"})
                    comp=c.execute("SELECT * FROM competitions WHERE id=? AND published=1 AND excluded_at IS NULL",(cid,)).fetchone()
                    if not comp or (comp["source"] in REVIEW_SOURCES and not comp["location_verified"]):raise ValueError("Tävlingen är inte publicerad")
                    if comp["self_registration"]:raise ValueError("Denna tävling anmäls direkt hos arrangören, inte via IKHP:s portal")
                    if deadline_info(comp)["internal_status"]!="open":
                        return self.json(409,{"code":"internal_closed","error":"IKHP:s interna anmälan är stängd. Anmäl dig i arrangörens system om anmälan fortfarande är öppen."})
                    cl=next((x for x in json.loads(comp["classes"]) if x["name"]==klass),None)
                    if not cl:raise ValueError("Vald klass erbjuds inte i tävlingen")
                    if not valid_class(cl,gender,birth,int(comp["date"][:4]),json.loads(comp["classes"])):raise ValueError("Vald klass är inte tillåten för deltagarens kön eller tävlingsålder")
                    regular,surcharge,total=event_info(comp,cl,events)
                    if comp["source"] in REVIEW_SOURCES and data.get("quoted_total")!=total:raise ValueError("Avgiften har ändrats. Ladda om anmälningssidan och kontrollera beloppet.")
                    if deadline_info(comp)["internal_status"]!="open":
                        return self.json(409,{"code":"internal_closed","error":"IKHP:s interna anmälan är stängd. Anmäl dig i arrangörens system om anmälan fortfarande är öppen."})
                    cur=c.execute("""INSERT INTO registrations(competition_id,name,birth_year,gender,email,class_name,events,regular_total,late_surcharge,total,created_at,other_info)
                      VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",(cid,name,birth,gender,email,klass,json.dumps(events,ensure_ascii=False),regular,surcharge,total,now(),other_info))
                    rid=cur.lastrowid
                    c.execute("INSERT INTO audit(registration_id,action,created_at) VALUES(?,?,?)",(rid,"Mottagen internt",now()))
                    reg=c.execute("SELECT * FROM registrations WHERE id=?",(rid,)).fetchone()
                email_status="demo"
                error="E-postutskick är avstängt i testmiljön"
                with connect() as c:c.execute("UPDATE registrations SET email_status=?,email_error=? WHERE id=?",(email_status,error,rid))
                return self.json(201,{"id":rid,"email_status":email_status,"regular_total":regular,"late_surcharge":surcharge,"total":total})
            if p=="/api/admin/webcalendar/sync":
                if not self.require_admin():return
                key=data.get("source")
                if key not in wc.SOURCES:raise ValueError("Okänd källa")
                if not wc.enabled(key):raise ValueError("Aktivera källans HTML_SYNC i Render efter kontroll av villkor")
                if wc.LOCKS[key].locked():return self.json(409,{"error":"Synkronisering pågår"})
                def run_web():
                    try:wc.sync(connect,key)
                    except Exception:pass
                threading.Thread(target=run_web,daemon=True).start()
                return self.json(202,{"message":"Synkronisering startad","window":er.import_window()})
            if p.startswith("/api/admin/webcalendar/complete/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                classes=data["classes"]
                if not isinstance(classes,list) or len(classes)>150:raise ValueError("Ogiltigt program")
                # Validate structure on a copy: unknown prices stay null in storage.
                checked=json.loads(json.dumps(classes))
                for cl in checked:
                    for e in cl["events"]:
                        for key in ("fee","late_fee"):
                            val=e.get(key)
                            if val is not None and (type(val) is not int or val<0 or val>100000):
                                raise ValueError("Ange heltalsavgifter eller null för okänd avgift")
                        if e.get("fee") is None:e["fee"]=0
                        if e.get("late_fee") is None:e["late_fee"]=e["fee"]
                validate_competition_classes(checked)
                for cl in classes:
                    for e in cl["events"]:
                        if e.get("day"):date.fromisoformat(e["day"])
                regular=data.get("regular") or None;final=data.get("final") or None
                for d in (regular,final):
                    if d:er.moment(d)
                if regular and final and final<regular:raise ValueError("Slutdatum före ordinarie anmälningsstopp")
                with connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    old=c.execute("SELECT * FROM competitions WHERE id=? AND excluded_at IS NULL",(cid,)).fetchone()
                    if not old or old["source"] not in WEB_SOURCES:raise ValueError("Tävlingen finns inte")
                    meta=json.loads(old["easy_meta"])
                    if data.get("signature")!=meta.get("program_signature"):raise ValueError("Programmet har uppdaterats. Ladda om och granska.")
                    meta.update(lastOrdinaryEntry=regular,lastLateEntry=final,issue="Avgifter saknas för vissa grenar" if any(e.get("fee") is None for cl in classes for e in cl["events"]) else "")
                    c.execute("INSERT OR REPLACE INTO webcalendar_overrides VALUES(?,?,?,?,?)",(cid,json.dumps(classes,ensure_ascii=False),regular,final,meta.get("program_signature","")))
                    c.execute("UPDATE competitions SET classes=?,regular_deadline=?,final_deadline=?,easy_meta=? WHERE id=?",(json.dumps(classes,ensure_ascii=False),(regular or "")[:10],(final or "")[:10],json.dumps(meta,ensure_ascii=False),cid))
                return self.json(200,{"ok":True})
            if p=="/api/admin/easyrecord/test":
                if not self.require_admin():return
                client=er.Client(); today=er.local_now().date().isoformat()
                try:items=client.calendar(today,today)
                except er.APIError as exc:return self.json(502,{"error":str(exc)})
                return self.json(200,{"message":"Autentisering och kalenderanrop lyckades","count":len(items)})
            if p=="/api/admin/easyrecord/sync":
                if not self.require_admin():return
                # Fixed server-side window; client dates cannot enlarge it.
                start=er.local_now().date();end=er.import_end(start)
                if not er.configured():raise ValueError("Ange EasyRecord-behörighet på servern")
                if er.SYNC_LOCK.locked():return self.json(409,{"error":"Synkronisering pågår"})
                def run():
                    try:er.sync(connect,start.isoformat(),end.isoformat())
                    except er.APIError as exc:er.STATE["message"]=str(exc)
                    except Exception:er.STATE["message"]="Synkronisering misslyckades"
                threading.Thread(target=run,daemon=True).start()
                return self.json(202,{"message":"Synkronisering startad","window":er.import_window()})
            if p.startswith("/api/admin/easyrecord/location/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                with connect() as c:
                    if not c.execute("UPDATE competitions SET location_verified=?,published=CASE WHEN ?=0 THEN 0 ELSE published END WHERE id=? AND source IN ('EasyRecord','Track & Field','WebAthletics','Roster Athletics (webb)') AND excluded_at IS NULL",(int(data.get("verified") is True),int(data.get("verified") is True),cid)).rowcount:raise ValueError("Tävlingen finns inte")
                return self.json(200,{"ok":True})
            if p=="/api/admin/import-roster":
                if not self.require_admin():return
                items=data.get("competitions",[])
                if not items:raise ValueError("Ingen tävlingslista angiven. Välj en JSON-fil eller använd den automatiska webbimporten.")
                if not isinstance(items,list) or len(items)>200:raise ValueError("Ange en lista med högst 200 tävlingar")
                added=0;skipped=0;outside_window=0
                today=er.local_now().date();end=er.import_end(today)
                with connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    for item in items:
                        if not isinstance(item,dict):raise ValueError("Ogiltig tävlingspost")
                        country=str(item.get("country","")).strip().lower()
                        if country not in ("se","swe","sweden","sverige"):
                            skipped+=1;continue
                        name=str(item.get("name","")).strip()
                        day=str(item.get("date", ""));regular=str(item.get("regular_deadline", ""));final=str(item.get("final_deadline", ""))
                        start_day=date.fromisoformat(day)
                        if not today<=start_day<=end:
                            outside_window+=1;skipped+=1;continue
                        for d in (regular,final):date.fromisoformat(d)
                        if not name or len(name)>200 or regular>final:raise ValueError("Felaktigt namn eller datum")
                        url=str(item.get("url", "")).strip()
                        parsed=urlparse(url)
                        if parsed.scheme!="https" or parsed.hostname not in ("rosterathletics.com","meets.rosterathletics.com","www.rosterathletics.com"):
                            raise ValueError("Tävlingen måste ha en giltig Roster Athletics-länk")
                        if er.excluded_match(c,"Roster Athletics",None,name,day,url):
                            skipped+=1;continue
                        classes=item.get("classes",[])
                        validate_competition_classes(classes)
                        if c.execute("SELECT 1 FROM competitions WHERE url=? OR (name=? COLLATE NOCASE AND date=?)",(url,name,day)).fetchone():
                            skipped+=1;continue
                        c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,url,published,source,classes) VALUES(?,?,?,?,?,0,'Roster Athletics',?)",(name,day,regular,final,url,json.dumps(classes,ensure_ascii=False)))
                        added+=1
                return self.json(200,{"added":added,"skipped":skipped,"outside_window":outside_window})
            if p=="/api/admin/competitions":
                if not self.require_admin():return
                name=str(data["name"]).strip();date.fromisoformat(data["date"]);date.fromisoformat(data["regular_deadline"]);date.fromisoformat(data["final_deadline"])
                if not name or data["regular_deadline"]>data["final_deadline"]:raise ValueError("Kontrollera tävlingens datum")
                classes=data["classes"]
                validate_competition_classes(classes)
                with connect() as c:
                    cur=c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,url,published,classes,self_registration) VALUES(?,?,?,?,?,?,?,?)",(name,data["date"],data["regular_deadline"],data["final_deadline"],str(data.get("url","")),int(bool(data.get("published",False))),json.dumps(classes,ensure_ascii=False),int(bool(data.get("self_registration",False)))))
                return self.json(201,{"id":cur.lastrowid})
            if p.startswith("/api/admin/edit-competition/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                name=str(data["name"]).strip()
                day=str(data["date"]);regular=str(data["regular_deadline"]);final=str(data["final_deadline"])
                for d in (day,regular,final):date.fromisoformat(d)
                if not name or len(name)>200 or regular>final:raise ValueError("Kontrollera namn och datum")
                classes=data["classes"]
                validate_competition_classes(classes)
                with connect() as c:
                    old=c.execute("SELECT source FROM competitions WHERE id=? AND excluded_at IS NULL",(cid,)).fetchone()
                    if not old:raise ValueError("Tävlingen finns inte")
                    if old["source"] not in ("Manuell","Demodata"):return self.json(403,{"error":"Endast manuellt registrerade tävlingar kan ändras"})
                    c.execute("UPDATE competitions SET name=?,date=?,regular_deadline=?,final_deadline=?,url=?,published=?,classes=?,self_registration=? WHERE id=? AND excluded_at IS NULL",(name,day,regular,final,str(data.get("url", "")),int(bool(data.get("published",False))),json.dumps(classes,ensure_ascii=False),int(bool(data.get("self_registration",False))),cid))
                return self.json(200,{"ok":True})
            if p.startswith("/api/admin/self-registration/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                with connect() as c:
                    if c.execute("UPDATE competitions SET self_registration=? WHERE id=? AND excluded_at IS NULL",(int(bool(data.get("self_registration",False))),cid)).rowcount==0:
                        raise ValueError("Tävlingen finns inte")
                return self.json(200,{"ok":True})
            if p.startswith("/api/admin/competition/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                with connect() as c:
                    old=c.execute("SELECT source,location_verified FROM competitions WHERE id=? AND excluded_at IS NULL",(cid,)).fetchone()
                    if old and old["source"] in REVIEW_SOURCES and not old["location_verified"] and data["published"]:raise ValueError("Bekräfta först att tävlingsplatsen ligger i Sverige")
                    if c.execute("UPDATE competitions SET published=? WHERE id=? AND excluded_at IS NULL",(int(bool(data["published"])),cid)).rowcount==0:raise ValueError("Tävlingen finns inte")
                return self.json(200,{"ok":True})
            if p.startswith("/api/admin/exclude-competition/"):
                if not self.require_admin():return
                cid=int(p.rsplit("/",1)[1])
                with connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    row=c.execute("SELECT id FROM competitions WHERE id=?",(cid,)).fetchone()
                    if not row:return self.json(404,{"error":"Tävlingen finns inte"})
                    c.execute("UPDATE competitions SET excluded_at=COALESCE(excluded_at,?),published=0 WHERE id=?",(now(),cid))
                return self.json(200,{"ok":True})
            if p.startswith("/api/admin/mark/"):
                if not self.require_admin():return
                rid=int(p.rsplit("/",1)[1])
                with connect() as c:
                    r=c.execute("SELECT status FROM registrations WHERE id=?",(rid,)).fetchone()
                    if not r:raise ValueError("Anmälan finns inte")
                    if r["status"]=="confirmed":raise ValueError("Redan bekräftad")
                    c.execute("UPDATE registrations SET status='confirmed' WHERE id=?",(rid,))
                    c.execute("INSERT INTO audit(registration_id,action,created_at) VALUES(?,?,?)",(rid,"Manuellt bekräftad som officiellt registrerad",now()))
                return self.json(200,{"ok":True})
            return self.json(404,{"error":"Okänd adress"})
        except (ValueError,KeyError,TypeError,OverflowError) as ex:return self.json(400,{"error":str(ex)})
        except Exception as ex:
            print("Server error:",repr(ex))
            return self.json(500,{"error":"Serverfel. Kontrollera serverloggen."})
if __name__=="__main__":
    if not ADMIN or not CLUB:raise SystemExit("Ange IKHP_ADMIN_PASSWORD och IKHP_CLUB_PASSWORD som miljövariabler före start.")
    init()
    threading.Thread(target=er.daily,args=(connect,),daemon=True).start()
    threading.Thread(target=wc.daily,args=(connect,),daemon=True).start()
    print(f"IKHP-portal körs på http://127.0.0.1:{PORT}")
    ThreadingHTTPServer(("0.0.0.0",PORT),Handler).serve_forever()
