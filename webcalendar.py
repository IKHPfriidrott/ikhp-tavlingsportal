"""Read-only public HTML calendar adapters. No athlete or registration requests."""
import os, re, json, time, threading, hashlib
from datetime import date, datetime, timedelta
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit, parse_qs
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import URLError, HTTPError
from urllib.robotparser import RobotFileParser
import easyrecord as er

SOURCES={"track":"Track & Field","webathletics":"WebAthletics","roster":"Roster Athletics (webb)"}
BASES={"track":"https://trackandfield.se/","webathletics":"https://webathletics.se/","roster":"https://meets.rosterathletics.com/"}
LOCKS={s:threading.Lock() for s in SOURCES}
STATE={s:{"running":False,"message":""} for s in SOURCES}
AGENT="IKHP-Tavlingsportal/26"
MONTHS={x:i for i,x in enumerate("jan feb mar apr maj jun jul aug sep okt nov dec".split(),1)}
MONTHS.update({"may":5,"oct":10})
MONTH_PATTERN=r"jan(?:uary|uari)?|feb(?:ruary|ruari)?|mar(?:ch|s)?|apr(?:il)?|maj|may|jun(?:e|i)?|jul(?:y|i)?|aug(?:ust|usti)?|sep(?:tember)?|okt(?:ober)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
# Positive city candidates only; not a proof of country, all need admin verification.
SWEDISH_CITIES=set("västerås|linköping|norrköping|nyköping|örebro|sätra|eskilstuna|stockholm|södertälje|solna|sandviken|askersund|tumba|finspång|gnesta|hallsberg|glanshammar|göteborg|huddinge|jönköping|huskvarna|uppsala|borås|malmö|lund|växjö|kalmar|karlstad|halmstad|gävle|umeå|luleå|sundsvall|falun|karlskrona|motala|mjölby|katrineholm|strängnäs|enköping|åkersberga|täby|bålsta|visby|östersund|helsingborg|kristianstad|varberg|skövde|trollhättan|vänersborg|alingsås|lerum|habo".split("|"))

def enabled(source):return os.getenv(source.upper()+"_HTML_SYNC","0")=="1"

class ImportErrorDetail(ValueError):pass

def safe_failure(exc):
    if isinstance(exc,ImportErrorDetail):return str(exc)
    if isinstance(exc,HTTPError):return "HTTP "+str(exc.code)
    if isinstance(exc,(URLError,TimeoutError)):return "Nätverks- eller TLS-fel / timeout"
    if isinstance(exc,ValueError):return str(exc)[:240]
    return "Oväntat fel ("+type(exc).__name__+") – se Render-logg"

class SameSiteRedirect(HTTPRedirectHandler):
    def __init__(self,hosts):self.hosts=hosts
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        u=urlsplit(newurl)
        if u.scheme!="https" or u.netloc not in self.hosts:raise ImportErrorDetail("Omdirigering till otillåten värd")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class PublicClient:
    def __init__(self,source):
        self.base=BASES[source];self.source=source;self.robot=None;self.last=0
        self.hosts=(urlsplit(self.base).netloc,"www."+urlsplit(self.base).netloc)
    def raw(self,url):
        parsed=urlsplit(url)
        if parsed.scheme!="https" or parsed.netloc not in self.hosts:
            raise ValueError("Otillåten webbadress")
        delay=max(1.0, self.robot.crawl_delay(AGENT) or self.robot.crawl_delay("*") or 0) if self.robot else 1.0
        if delay>60:raise ValueError("robots.txt kräver längre intervall än importen stödjer")
        time.sleep(max(0,delay-(time.monotonic()-self.last)));self.last=time.monotonic()
        req=Request(url,headers={"User-Agent":AGENT,"Accept":"text/html,text/plain"})
        with build_opener(SameSiteRedirect(self.hosts)).open(req,timeout=20) as r:
            raw=r.read(3_000_001)
            if len(raw)>3_000_000:raise ValueError("För stort webbsvar")
            return raw.decode(r.headers.get_content_charset() or "utf-8",errors="replace")
    def ensure_allowed(self,url):
        if self.robot is None:
            self.robot=RobotFileParser()
            try:self.robot.parse(self.raw(urljoin(self.base,"robots.txt")).splitlines())
            except URLError as exc:
                if getattr(exc,"code",None)==404:self.robot.parse([])
                else:raise ImportErrorDetail("robots.txt: "+safe_failure(exc)+"; hämtning avbruten") from None
        if not self.robot.can_fetch(AGENT,url):raise ImportErrorDetail("robots.txt tillåter inte hämtning av kalendern")
    def get(self,url):
        self.ensure_allowed(url)
        try:return self.raw(url)
        except (URLError,TimeoutError) as exc:raise ImportErrorDetail("Kalendersida: "+safe_failure(exc)) from None

class HTML(HTMLParser):
    """Extract ordered headings, lines and hyperlink labels, without executing scripts."""
    BLOCK=set("h1 h2 h3 h4 h5 h6 p div section article li tr td th br dt dd ul ol table header footer".split())
    def __init__(self,html):
        super().__init__(convert_charrefs=True);self.lines=[];self.buf=[];self.links=[];self.skip=0;self.a=None;self.cards=[];self.heading=None;self.headbuf=[]
        self.feed(html);self.flush()
    def flush(self):
        line=" ".join("".join(self.buf).split())
        if line:self.lines.append(line)
        self.buf=[]
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style"):self.skip+=1
        if self.skip:return
        if tag in self.BLOCK:self.flush()
        if tag=="a":self.a=[dict(attrs).get("href",""),[],len(self.lines),[],[],False]
        if self.a:
            if tag in ("h4","h5","h6"):self.a[5]=True
            if tag=="div":self.a[4].extend(dict(attrs).get("class","").split())
    def handle_endtag(self,tag):
        if tag in ("script","style"):
            self.skip=max(0,self.skip-1);return
        if self.skip:return
        if tag=="a" and self.a:
            href,parts,i,heads,classes,_=self.a;label=" ".join(" ".join(parts).split());self.links.append((href,label,i));self.cards.append((href,label,i," ".join("".join(heads).split()),classes));self.a=None
        if self.a and tag in ("h4","h5","h6"):self.a[5]=False
        if tag in self.BLOCK:self.flush()
    def handle_data(self,data):
        if self.skip:return
        self.buf.append(data)
        if self.a:
            self.a[1].append(data)
            if self.a[5]:self.a[3].append(data)

def class_info(label):
    label=label.strip().upper()
    label={"M":"MS","MÄN":"MS","K":"KS","KVINNOR":"KS"}.get(label,label)
    if label in ("MS","KS"):return {"name":label,"gender":"P" if label=="MS" else "F","age":None,"events":[]}
    m=re.fullmatch(r"([PFMK])(\d{1,2})",label)
    if m:return {"name":label,"gender":"P" if m[1] in "PM" else "F","age":int(m[2]),"events":[]}
    return None

def month_day(value,anchor):
    m=re.search(r"\b(\d{1,2})\s+("+MONTH_PATTERN+r")\b",value.lower())
    if not m or m[2][:3] not in MONTHS:return None
    choices=[]
    for year in (anchor.year-1,anchor.year,anchor.year+1):
        try:choices.append(date(year,MONTHS[m[2][:3]],int(m[1])))
        except ValueError:pass
    return min(choices,key=lambda d:abs((d-anchor).days)) if choices else None

def track_list(html,today):
    doc=HTML(html);result={}
    for href,label,i,head,css in doc.cards:
        u=urlsplit(urljoin(BASES["track"],href))
        if u.netloc not in ("trackandfield.se","www.trackandfield.se") or u.path.lower().rstrip("/") not in ("/home/competition","/compinfo","/compinfo/index"):continue
        code=(parse_qs(u.query).get("comp") or [""])[0]
        if not re.fullmatch(r"\d{1,10}",code):continue
        in_upcoming="upcoming-banner" in css or "today-card" in css
        if in_upcoming:
            # Dates shown as e.g. 08–10 Jan, Tuesday 22 December, not archive YY-MM-DD.
            value=label[len(head):].strip() if head and label.startswith(head) else label
            m=re.search(r"\b(\d{1,2})(?:\s*[–—-]\s*\d{1,2})?\s+("+MONTH_PATTERN+r")\b",value,re.I)
            if not m:continue
            day=None
            for y in (today.year,today.year+1):
                try:d=date(y,MONTHS[m[2].lower()[:3]],int(m[1]))
                except ValueError:continue
                if today<=d<=er.import_end(today):day=d;break
            if day is None:continue
            label=head or label
        else:
            # legacy upcoming table, never parse archive rows as future cards.
            context=" ".join(doc.lines[max(0,i-2):i+1])
            m=next(iter(reversed(list(re.finditer(r"\b(\d{2})-(\d{2})-(\d{2})(?:/(\d{2}))?\b",context)))),None)
            if not m:continue
            try:day=date(2000+int(m[1]),int(m[2]),int(m[3]))
            except ValueError:continue
            if day<today or day>er.import_end(today):continue
        result[code]=(label,day)
    return result

def track_detail(html,code,anchor,name):
    doc=HTML(html);lines=doc.lines
    def field(*labels):
        for line in lines:
            for label in labels:
                m=re.match(re.escape(label)+r"\s*:\s*(.+)",line,re.I)
                if m:return m[1].strip()
        return ""
    country=field("Nation","Land")
    if not country:raise ImportErrorDetail("Nation saknas på tävlingssidan")
    if country.upper() not in ("SWE","SE","SWEDEN","SVERIGE"):return None
    title=field("Datum","Date");days=re.split(r"\s*[–—-]\s*",title)
    start=month_day(days[0],anchor) if title else anchor
    if title and start is None and len(days)>1 and re.fullmatch(r"\d{1,2}",days[0].strip()):
        last_day=month_day(days[-1],anchor)
        if last_day:start=last_day.replace(day=int(days[0]))
    if start!=anchor:raise ValueError("Datum i kalender och tävlingsinfo skiljer sig")
    end=month_day(days[-1],anchor) if len(days)>1 else anchor
    if not end or end<start:raise ValueError("Ogiltigt slutdatum")
    deadline=field("Anmäl senast","Enter latest")
    dd=month_day(deadline,anchor);tm=re.search(r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\b",deadline)
    ordinary=stamp(dd,tm)
    # Program headings and lines verified on public CompInfo pages.
    classes=[];current=None;eventday=None;in_program=False;unparsed=[]
    for line in lines:
        if line.casefold() in ("grenprogram","event programme"):in_program=True;continue
        if not in_program:continue
        if line.startswith("©"):break
        cl=class_info(line)
        if cl:current=cl;classes.append(cl);eventday=None;continue
        if month_day(line,anchor) and re.match(r"^(?:mån|tis|ons|tor|fre|lör|sön|mon|tue|wed|thu|fri|sat|sun)\s",line,re.I):
            eventday=month_day(line,anchor);continue
        if current and eventday and start<=eventday<=end:
            # Unknown line or class heading should not be misread as a discipline.
            if not re.match(r"^(?:\d|höjd|stav|längd|tresteg|kula|diskus|slägga|spjut|vikt|femkamp|sjukamp|tiokamp|gång|trekamp|fyrkamp|kast|terräng)",line,re.I):
                current=None;unparsed.append(line);continue
            for event in line.split(","):
                event=event.strip()
                if not event:continue
                if any(e["name"]==event and e["day"]==eventday.isoformat() for e in current["events"]):continue
                current["events"].append({"name":event,"day":eventday.isoformat(),"fee":None,"late_fee":None})
        elif in_program:unparsed.append(line)
    classes=[cl for cl in classes if cl["events"]]
    for cl in classes:
        for ev in cl["events"]:
            if sum(e["name"]==ev["name"] for e in cl["events"])>1:ev["_duplicate"]=True
        for ev in cl["events"]:
            if ev.pop("_duplicate",False):ev["name"]+=" ("+ev["day"]+")"
    url=BASES["track"]+"CompInfo?comp="+code
    website=next((er.link(urljoin(url,h)) for h,l,_ in doc.links if l.casefold() in ("website","hemsida","webbplats") and er.link(urljoin(url,h))),"")
    return dict(code=code,name=name,date=start.isoformat(),classes=classes,url=website or url,meta={"city":field("Ort","City"),"venueName":field("Arena"),"organizer":field("Arrangör","Organizer"),"countryShort":"SWE","endDate":end.isoformat(),"lastOrdinaryEntry":ordinary,"lastLateEntry":None,"urlEntry":BASES["track"]+"Home/Competition?comp="+code,"program_url":url,"issue":"Kontrollera grenprogram och komplettera avgifter"+(" (okända programrader)" if unparsed else "")})

def stamp(day,tm=None):
    if not day:return None
    if not tm:return day.isoformat()+" 23:59:59"
    h,m,s=int(tm[1]),int(tm[2]),int(tm[3] or 0)
    return datetime(day.year,day.month,day.day,h,m,s).strftime("%Y-%m-%d %H:%M:%S")

def wa_list(html,today):
    doc=HTML(html);ls=doc.lines;result=[]
    start=next((i for i,l in enumerate(ls) if l.casefold()=="kommande tävlingar"),None)
    if start is None:raise ImportErrorDetail("WebAthletics kalender har inte laddats; JavaScript-rendering krävs")
    stop=next((i for i in range(start+1,len(ls)) if ls[i].casefold() in ("senaste resultaten","resultatarkiv")),len(ls))
    for i in range(start+2,stop):
        m=re.fullmatch(r"(\d{4}-\d{2}-\d{2})(?:\s*[-–]\s*(\d{4}-\d{2}-\d{2}))?",ls[i])
        if not m or " - " not in ls[i-1]:continue
        name,city=ls[i-1].rsplit(" - ",1)
        if city.casefold() not in SWEDISH_CITIES | {x.strip().casefold() for x in os.getenv("WEBATHLETICS_SWEDISH_CITIES","").split(",") if x.strip()}:continue
        day=date.fromisoformat(m[1]);end=date.fromisoformat(m[2] or m[1])
        if not today<=day<=er.import_end(today):continue
        j=next((k-1 for k in range(i+1,stop) if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:\s*[-–]\s*\d{4}-\d{2}-\d{2})?",ls[k]) and " - " in ls[k-1]),stop)
        block=" ".join(ls[i+1:j]);links=[(urljoin(BASES["webathletics"],h),l) for h,l,k in doc.links if i<=k<j]
        entry=next((u for u,l in links if re.fullmatch(r"https://(?:www\.)?webathletics\.se/registration/\d+/?",u)), "")
        invite=next((er.link(u) for u,l in links if l.casefold()=="inbjudan" and er.link(u)),"")
        reference=next((re.fullmatch(r"https://(?:www\.)?webathletics\.se/(?:entrylist|regeditrequest|confirmation|events)/(\d+)/?",u) for u,l in links if re.fullmatch(r"https://(?:www\.)?webathletics\.se/(?:entrylist|regeditrequest|confirmation|events)/(\d+)/?",u)),None)
        code=entry.rstrip("/").rsplit("/",1)[-1] if entry else reference[1] if reference else "calendar-"+hashlib.sha256((name.casefold()+city.casefold()+m[1]).encode()).hexdigest()[:20]
        if not entry and reference and any(l.casefold()=="anmälan" for u,l in links):
            entry=BASES["webathletics"]+"registration/"+code
        dl=re.search(r"Senast\s+(\d{4}-\d{2}-\d{2})(?:\s+(?:kl\.\s*)?(\d{1,2}:\d{2}(?::\d{2})?))?",block,re.I)
        ordinary=stamp(date.fromisoformat(dl[1]),re.search(r"(\d{1,2}):(\d{2})(?::(\d{2}))?",dl[2]) if dl[2] else None) if dl else None
        result.append(dict(code=code,name=name,date=day.isoformat(),classes=[],url=invite or entry or BASES["webathletics"],meta={"city":city,"endDate":end.isoformat(),"countryShort":None,"lastOrdinaryEntry":ordinary,"lastLateEntry":None,"urlEntry":entry,"urlInvite":invite,"issue":"Grenprogram och avgifter måste kompletteras från tävlingsinbjudan; kontrollera svensk tävlingsplats."}))
    return result

def migrate(c):
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS webcalendar_code ON competitions(source,external_code) WHERE source IN ('Track & Field','WebAthletics')")
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS roster_web_code ON competitions(source,external_code) WHERE source='Roster Athletics (webb)'")
    c.execute("CREATE TABLE IF NOT EXISTS webcalendar_overrides(competition_id INTEGER PRIMARY KEY REFERENCES competitions(id), classes TEXT NOT NULL, regular TEXT, final TEXT, signature TEXT NOT NULL)")

def signature(classes):
    return json.dumps([(cl["name"],[(ev["name"],ev.get("day")) for ev in cl["events"]]) for cl in classes],ensure_ascii=False)

def save_item(c,source,item,skip_reasons=None):
    name,day,code,url,meta,classes=(item[k] for k in ("name","date","code","url","meta","classes"))
    old=c.execute("SELECT * FROM competitions WHERE source=? AND external_code=?",(source,code)).fetchone()
    # Transition from pre-opening provisional identifier to official registration ID.
    if not old and source=="WebAthletics":
        old=c.execute("SELECT * FROM competitions WHERE source=? AND external_code LIKE 'calendar-%' AND name=? COLLATE NOCASE AND date=?",(source,name,day)).fetchone()
    def skip(reason):
        if skip_reasons is not None:skip_reasons[reason]=skip_reasons.get(reason,0)+1
        return "skipped"
    if old and old["excluded_at"]:return skip("tidigare borttagen")
    # Temporary missing Roster programme: do not overwrite existing details or administrator corrections.
    if old and source==SOURCES["roster"] and meta.get("program_incomplete"):return skip("befintlig, program saknas")
    if er.excluded_match(c,source,code,name,day,url):return skip("tidigare borttagen")
    if not old and c.execute("SELECT 1 FROM competitions WHERE (name=? COLLATE NOCASE AND date=?) OR (url=? AND url NOT IN ('','https://webathletics.se/'))",(name,day,url)).fetchone():return skip("dubblett")
    sig=signature(classes);meta["program_signature"]=sig
    verified=0
    if old:
        prev=json.loads(old["easy_meta"]);verified=int(bool(old["location_verified"] and all(prev.get(k)==meta.get(k) for k in ("city","countryShort","venueName"))))
        override=c.execute("SELECT * FROM webcalendar_overrides WHERE competition_id=?",(old["id"],)).fetchone()
        if override and override["signature"]==sig:
            classes=json.loads(override["classes"])
            # Preserve manual deadline only when missing at source; final always manual.
            if not meta.get("lastOrdinaryEntry"):meta["lastOrdinaryEntry"]=override["regular"]
            meta["lastLateEntry"]=override["final"]
            meta["issue"]=("Avgifter saknas för vissa grenar" if any(e.get("fee") is None for cl in classes for e in cl["events"]) else "") if classes else meta["issue"]
        elif override:
            verified=0
            meta["issue"]="Grenprogram ändrat hos källan; komplettera och granska på nytt."
    regular=(meta.get("lastOrdinaryEntry") or "")[:10];final=(meta.get("lastLateEntry") or "")[:10]
    if final and final<regular:meta["lastLateEntry"]=None;final=""
    args=(name,day,regular,final,url,json.dumps(classes,ensure_ascii=False),json.dumps(meta,ensure_ascii=False))
    if old:
        c.execute("UPDATE competitions SET name=?,date=?,regular_deadline=?,final_deadline=?,url=?,classes=?,easy_meta=?,external_code=?,location_verified=?,published=CASE WHEN ?=0 THEN 0 ELSE published END WHERE id=?",args+(code,verified,verified,old["id"]))
        return "updated"
    c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,url,classes,easy_meta,source,external_code) VALUES(?,?,?,?,?,?,?,?,?)",args+(source,code))
    return "added"

def sync(connect,key,client=None,today=None):
    if not LOCKS[key].acquire(False):raise ValueError("Synkronisering pågår")
    STATE[key].update(running=True,message="Hämtar offentliga tävlingsuppgifter")
    counts=dict(added=0,updated=0,skipped=0,errors=0)
    try:
        client=client or PublicClient(key);today=today or er.local_now().date()
        notes=[]
        # For Roster the application shell is not useful. Check robots for the
        # exact filtered URL and navigate to it directly in Chromium instead.
        if key!="roster":html=client.get(BASES[key])
        if key=="track":
            if not re.search(r"Kommande tävlingar|Upcoming competiti?ons",html,re.I):raise ImportErrorDetail("Track & Fields kalenderrubrik saknas")
            items=[]
            candidates=track_list(html,today)
            if not candidates:notes.append("Inga kommande tävlingskort med tolkningsbara datum hittades")
            for code,(name,day) in list(candidates.items())[:150]:
                try:
                    item=track_detail(client.get(BASES[key]+"CompInfo?comp="+code),code,day,name)
                    if item:items.append(item)
                    else:
                        counts["skipped"]+=1
                        with connect() as c:c.execute("UPDATE competitions SET published=0,location_verified=0 WHERE source=? AND external_code=?",(SOURCES[key],code))
                except (ValueError,URLError,TimeoutError) as exc:
                    counts["errors"]+=1
                    if len(notes)<3:notes.append("Tävlings-ID "+code+": "+safe_failure(exc))
            notes.insert(0,str(len(candidates))+" tävlingskort hittades")
        elif key=="webathletics":
            if not any(x.casefold()=="kommande tävlingar" for x in HTML(html).lines):
                from webcalendar_browser import render_wa
                html=render_wa(client)
            items=wa_list(html,today)
            notes.append(str(len(items))+" svenska kalenderkandidater")
        else:
            from webcalendar_browser import roster_items,roster_list_url
            client.ensure_allowed(roster_list_url(today,er.import_end(today)))
            items,extra,errors=roster_items(client,today)
            counts["errors"]+=errors
            notes.extend(extra)
        skip_reasons={}
        for item in items:
            # Final guard before touching the database, independent of adapter parsing.
            if not today<=date.fromisoformat(item["date"])<=er.import_end(today):
                counts["skipped"]+=1
                skip_reasons["utanför perioden"]=skip_reasons.get("utanför perioden",0)+1
                continue
            with connect() as c:
                c.execute("BEGIN IMMEDIATE");counts[save_item(c,SOURCES[key],item,skip_reasons)]+=1
        if key=="roster" and skip_reasons:notes.append("Överhoppade: "+", ".join(f"{n} {reason}" for reason,n in skip_reasons.items()))
        if not counts["errors"] or (items and key!="roster"):
            with connect() as c:c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(key+"_html_last_success",er.local_now().isoformat()))
        prefix="Synk ofullständig: " if key=="roster" and counts["errors"] else "Synk klar: "
        STATE[key]["message"]=prefix+"{added} nya, {updated} uppdaterade, {skipped} överhoppade, {errors} fel. ".format(**counts)+"; ".join(notes)
        if key=="roster":print("Webbimport",key,STATE[key]["message"],flush=True)
        return counts
    except Exception as exc:
        STATE[key]["message"]="Hämtningen avbröts: "+safe_failure(exc)
        print("Webbimport",key,STATE[key]["message"],flush=True)
        raise
    finally:
        STATE[key]["running"]=False;LOCKS[key].release()

def daily(connect):
    while True:
        for key in SOURCES:
            try:
                if not enabled(key) or LOCKS[key].locked():continue
                today=er.local_now().date().isoformat()
                with connect() as c:
                    row=c.execute("SELECT value FROM settings WHERE key=?",(key+"_html_daily_attempt",)).fetchone()
                    if row and row["value"]==today:continue
                    c.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(key+"_html_daily_attempt",today))
                sync(connect,key)
            except Exception:pass
        time.sleep(60)
