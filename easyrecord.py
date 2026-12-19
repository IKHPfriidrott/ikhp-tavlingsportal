"""Read-only EasyRecord calendar adapter (OpenAPI 0.6.0)."""
import os, json, time, threading
from calendar import monthrange
from datetime import datetime, date, timedelta
from zoneinfo import ZoneInfo
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlparse

BASE = "https://easyrecord.se/api/"
TZ = ZoneInfo("Europe/Stockholm")
SYNC_LOCK = threading.Lock()
STATE = {"running": False, "message": ""}
def local_now():
    return datetime.now(TZ).replace(tzinfo=None)
def import_end(today):
    """Three calendar months, inclusive, clamped to the last day of the target month."""
    year,idx=divmod(today.year*12+today.month-1+3,12)
    month=idx+1
    return date(year,month,min(today.day,monthrange(year,month)[1]))
def import_window(today=None):
    today=today or local_now().date()
    return {"fromDate":today.isoformat(),"toDate":import_end(today).isoformat()}
def configured():
    return bool(os.getenv("EASYRECORD_TOKEN") or (os.getenv("EASYRECORD_USERNAME") and os.getenv("EASYRECORD_PASSWORD")))
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None
class APIError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status
class Client:
    def __init__(self):
        self.token = os.getenv("EASYRECORD_TOKEN", "")
        self.last = 0
    def request(self, path, body=None, authenticated=True):
        # Fixed origin, no redirects: credentials cannot be forwarded elsewhere.
        headers = {"Accept":"application/json"}
        if authenticated:
            if not self.token: self.authenticate()
            headers["Authorization"] = "Bearer " + self.token
        if body is not None: headers["Content-Type"] = "application/json"
        for attempt in range(2):
            time.sleep(max(0, .15 - (time.monotonic()-self.last)))
            self.last = time.monotonic()
            req = Request(BASE+path, data=None if body is None else json.dumps(body).encode(), headers=headers)
            try:
                with build_opener(NoRedirect()).open(req, timeout=20) as r:
                    raw=r.read(8_000_001)
                    if len(raw)>8_000_000: raise APIError("EasyRecord-svaret är för stort")
                    return json.loads(raw)
            except HTTPError as e:
                if e.code==429 and attempt==0:
                    time.sleep(11); continue
                raise APIError("EasyRecord svarade HTTP "+str(e.code),e.code) from None
            except (URLError, TimeoutError, ValueError):
                raise APIError("EasyRecord kunde inte nås eller gav ogiltigt JSON-svar") from None
    def authenticate(self):
        if not configured(): raise APIError("EasyRecord-behörighet saknas i miljövariabler")
        data=self.request("user/authenticate",{"username":os.getenv("EASYRECORD_USERNAME",""),"password":os.getenv("EASYRECORD_PASSWORD","")},False)
        # Authentication response is not described in supplied specification.
        token=data if isinstance(data,str) else next((data.get(k) for k in ("token","accessToken","access_token","jwt") if isinstance(data.get(k),str)),None) if isinstance(data,dict) else None
        if not token or any(x.isspace() for x in token): raise APIError("Okänt autentiseringssvar. Verifiera tokenfältet med EasyRecord.")
        self.token=token
    def calendar(self, start, end):
        result=self.request("calendar/listCompetitions?"+urlencode({"fromDate":start,"toDate":end}))
        if not isinstance(result,list): raise APIError("Kalendersvaret är inte en lista")
        return result
    def programme(self, code):
        return self.request("calendar/"+quote(code,safe="")+"/getCompetition")
def link(value):
    if not isinstance(value,str):return ""
    try:
        p=urlparse(value)
        return value if p.scheme in ("https","http") and p.hostname and not p.username and not p.password else ""
    except ValueError:return ""
def moment(value):
    if not value:return None
    return datetime.strptime(value,"%Y-%m-%d %H:%M:%S")
def fee_at(event, at):
    """Last applicable row wins, as specified. Null amount is unknown, not zero."""
    rows=event.get("fees",[])
    active=[r for r in rows if not r.get("validFrom") or moment(r["validFrom"])<=at]
    if not active:return None
    row=active[-1]; amount=row.get("amountStandard")
    if type(amount)!=int or amount<0:return None
    if row.get("lateEntryFee"):
        ordinary=[r for r in active if not r.get("lateEntryFee")]
        base=ordinary[-1].get("amountStandard") if ordinary else None
        if type(base)!=int or base<0:return None
        return min(base,amount),max(0,amount-base),amount
    return amount,0,amount
def classes_from(events):
    groups={}
    for e in events:
        name=e.get("className"); en=e.get("eventName")
        if not isinstance(name,str) or not name.strip() or not isinstance(en,str) or not en.strip():raise ValueError("Klass eller gren saknar namn")
        name=name.strip(); gender={"Men":"P","Women":"F","Mix":"Mix"}.get(e.get("classGender"),"?")
        lo=e.get("classAgeMin"); hi=e.get("classAgeMax")
        age=hi if type(hi)==int and 1<=hi<125 else lo if type(lo)==int and lo>0 else None
        if name.upper() in ("KS","MS","KVINNOR","MÄN"):age=None
        key=(name,gender,lo,hi)
        cl=groups.setdefault(key,{"name":name,"gender":gender,"age":age,"age_min":lo,"age_max":hi,"events":[]})
        extra=e.get("eventExtra")
        label=en.strip()+(" ("+extra.strip()+")" if isinstance(extra,str) and extra.strip() else "")
        if any(x["name"]==label for x in cl["events"]):raise ValueError("Dubblerad gren i programmet")
        fees=e.get("fees") or []
        if not isinstance(fees,list):raise ValueError("Ogiltig avgiftslista")
        for r in fees:
            if not isinstance(r,dict):raise ValueError("Ogiltig avgiftsrad")
            moment(r.get("validFrom"))
        cl["events"].append({"name":label,"fees":fees,"full":bool(e.get("full")),"relay":bool(e.get("relay")),"combinedEvent":bool(e.get("combinedEvent")),"firstStartTime":e.get("firstStartTime"),"comment":e.get("comment")})
    result=list(groups.values())
    if len({c["name"] for c in result})!=len(result):raise ValueError("Klassnamn är inte entydiga")
    return result
def migrate(c):
    cols={r["name"] for r in c.execute("PRAGMA table_info(competitions)")}
    for name,kind in [("external_code","TEXT"),("location_verified","INTEGER NOT NULL DEFAULT 0"),("easy_meta","TEXT NOT NULL DEFAULT '{}'"),("excluded_at","TEXT")]:
        if name not in cols:c.execute("ALTER TABLE competitions ADD COLUMN "+name+" "+kind)
    c.execute("CREATE UNIQUE INDEX IF NOT EXISTS easyrecord_code ON competitions(external_code) WHERE source='EasyRecord'")
def excluded_match(c, source, code, name, day, url=""):
    """Keep excluded competition identities in the original row, preserving history."""
    return c.execute("""SELECT 1 FROM competitions WHERE excluded_at IS NOT NULL AND (
      (source=? AND external_code=?)
      OR (source='Roster Athletics' AND ?='Roster Athletics' AND url!='' AND url=?)
      OR (name=? COLLATE NOCASE AND date=?)) LIMIT 1""",(source,code,source,url,name,day)).fetchone() is not None
def sync(connect, start, end, client=None):
    if not SYNC_LOCK.acquire(False):raise APIError("Synkronisering pågår redan")
    STATE.update(running=True,message="Hämtar tävlingar")
    counts={"added":0,"updated":0,"skipped":0,"review":0,"errors":0}
    try:
        client=client or Client()
        items=client.calendar(start,end)
        seen=set()
        for item in items:
            try:
                code=item["code"]; name=item["name"]
                if not isinstance(code,str) or not code or not isinstance(name,str) or not name.strip():raise ValueError()
                if code in seen:continue
                seen.add(code)
                day=date.fromisoformat(item["startDate"]).isoformat()
                last=date.fromisoformat(item["endDate"]).isoformat()
                if last<day:raise ValueError()
                # Enforce the requested interval even if the supplier returns extra rows.
                if not start<=day<=end:
                    counts["skipped"]+=1;continue
                # Organizer nationality is not event-location nationality.
                # All SWE candidates require explicit local review before publication.
                if item.get("countryShort")!="SWE":
                    with connect() as c:c.execute("UPDATE competitions SET location_verified=0,published=0 WHERE source='EasyRecord' AND external_code=?",(code,))
                    counts["skipped"]+=1;continue
                with connect() as c:
                    if excluded_match(c,"EasyRecord",code,name,day):
                        counts["skipped"]+=1;continue
                detail=None
                issue=""
                if item.get("programmeAvailable"):
                    try:
                        detail=client.programme(code)
                        if not isinstance(detail,dict) or detail.get("code")!=code or not isinstance(detail.get("events"),list):raise ValueError()
                        classes=classes_from(detail["events"])
                    except (APIError,ValueError,TypeError,KeyError) as err:
                        if isinstance(err,APIError) and err.status in (401,429):raise
                        issue="Programmet kunde inte hämtas eller tolkas"
                        counts["errors"]+=1;classes=[]
                else:
                    issue="Programmet är inte tillgängligt";classes=[]
                meta={k:item.get(k) for k in ("city","venueName","organizer","countryShort","endDate","entryOpenFrom","lastOrdinaryEntry","lastLateEntry","entryStatus","urlEntry","urlInvite","urlPM")}
                for k in ("entryOpenFrom","lastOrdinaryEntry","lastLateEntry"):moment(meta[k])
                meta["issue"]=issue
                meta["checked_at"]=local_now().isoformat()
                regular=(meta["lastOrdinaryEntry"] or "")[:10]
                final=(meta["lastLateEntry"] or meta["lastOrdinaryEntry"] or "")[:10]
                url=link(item.get("urlHomepage")) or link(item.get("urlEntry"))
                with connect() as c:
                    c.execute("BEGIN IMMEDIATE")
                    if excluded_match(c,"EasyRecord",code,name,day):
                        counts["skipped"]+=1;continue
                    old=c.execute("SELECT * FROM competitions WHERE source='EasyRecord' AND external_code=?",(code,)).fetchone()
                    if not old and c.execute("SELECT 1 FROM competitions WHERE source!='EasyRecord' AND ((url!='' AND url IN (?,?)) OR (name=? COLLATE NOCASE AND date=?))",(url,link(item.get("urlEntry")),name,day)).fetchone():
                        counts["skipped"]+=1;continue
                    verified=0
                    if old:
                        oldmeta=json.loads(old["easy_meta"])
                        verified=int(bool(old["location_verified"] and all(meta.get(k)==oldmeta.get(k) for k in ("city","venueName","countryShort"))))
                        c.execute("UPDATE competitions SET name=?,date=?,regular_deadline=?,final_deadline=?,url=?,classes=?,easy_meta=?,location_verified=?,published=CASE WHEN ?=0 THEN 0 ELSE published END WHERE id=?",(name,day,regular,final,url,json.dumps(classes,ensure_ascii=False),json.dumps(meta,ensure_ascii=False),verified,verified,old["id"]))
                        counts["updated"]+=1
                    else:
                        c.execute("INSERT INTO competitions(name,date,regular_deadline,final_deadline,url,classes,source,external_code,easy_meta) VALUES(?,?,?,?,?,?,'EasyRecord',?,?)",(name,day,regular,final,url,json.dumps(classes,ensure_ascii=False),code,json.dumps(meta,ensure_ascii=False)))
                        counts["added"]+=1
                    counts["review"]+=not verified
            except (ValueError,TypeError,KeyError,AttributeError):
                counts["errors"]+=1
        # Unlisted/foreign organizer: prevent public display in the scanned interval
        # without deleting records or changing the administrator's publication flag.
        with connect() as c:
            for r in c.execute("SELECT id,external_code,date,easy_meta FROM competitions WHERE source='EasyRecord'").fetchall():
                m=json.loads(r["easy_meta"])
                if start<=r["date"]<=end and r["external_code"] not in seen:
                    c.execute("UPDATE competitions SET location_verified=0,published=0 WHERE id=?",(r["id"],))
            c.execute("INSERT OR REPLACE INTO settings VALUES('easyrecord_last_success',?)",(local_now().isoformat(),))
        STATE["message"]=(f"Synk klar: {counts['added']} nya, {counts['updated']} uppdaterade, {counts['skipped']} överhoppade, {counts['review']} behöver ortsgranskning, {counts['errors']} fel.")
        return counts
    except Exception:
        STATE["message"]="Synkronisering avbruten. Kontrollera anslutning och försök igen."
        raise
    finally:
        STATE["running"]=False
        SYNC_LOCK.release()
def daily(connect):
    while True:
        try:
            if configured() and os.getenv("EASYRECORD_DAILY_SYNC","1")=="1":
                today=local_now().date()
                with connect() as c:
                    r=c.execute("SELECT value FROM settings WHERE key='easyrecord_daily_attempt'").fetchone()
                    due=not r or r["value"]!=today.isoformat()
                    if due:c.execute("INSERT OR REPLACE INTO settings VALUES('easyrecord_daily_attempt',?)",(today.isoformat(),))
                if due:sync(connect,today.isoformat(),import_end(today).isoformat())
        except Exception:
            STATE["message"]="Daglig synkronisering misslyckades. Testa anslutningen manuellt."
        time.sleep(60)
