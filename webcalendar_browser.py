"""Optional Chromium rendering of public calendars (no login or entries)."""
import os,re,base64,json,time
from contextlib import contextmanager
from datetime import datetime,date,timedelta
from urllib.parse import urlsplit,parse_qs,urlencode
from easyrecord import import_end
from webcalendar import AGENT,ImportErrorDetail,BASES,stamp, safe_failure

ROSTER_LIST="https://meets.rosterathletics.com/public/competitions"
# Actual public calendar request identified in the v27 Render diagnostic.
ROSTER_SEARCH_URL="https://api.meets.rosterathletics.com/api/public/meeting/search/v2"
ROSTER_SESSION_URL="https://api.meets.rosterathletics.com/api/auth/session-restore"

def roster_search_request(req,domain):
    """Only the public page's anonymous search POST, never login or registrations."""
    if domain!="rosterathletics.com" or req.method!="POST" or req.resource_type not in ("xhr","fetch") or req.url!=ROSTER_SEARCH_URL:
        return False
    try:
        # The request must originate from the public competitions list, not
        # an admin, registration, login, iframe on a foreign host, or tool.
        origin=urlsplit(req.frame.url)
        if origin.scheme!="https" or origin.netloc!="meets.rosterathletics.com" or origin.path.rstrip("/")!="/public/competitions":
            return False
        headers=req.all_headers()
        if headers.get("authorization") or headers.get("proxy-authorization"):
            return False
        if headers.get("origin") not in (None,"https://meets.rosterathletics.com"):
            return False
        # Do not log or alter the page's actual search criteria. Bound its size.
        payload=req.post_data_buffer
        return payload is not None and 0<len(payload)<=32768
    except Exception:
        return False

def forward_roster_search(route,diagnostics):
    """Forward exactly the observed request, return the original response.
    No following redirects (including 307/308 which could repeat a POST).
    """
    if diagnostics:diagnostics.search_attempted=True
    response=None
    try:
        response=route.fetch(max_redirects=0,max_retries=0,timeout=30000)
        status=response.status
        if diagnostics:diagnostics.search_status=status
        if 300<=status<400:
            if diagnostics:
                diagnostics.search_failed=True
                diagnostics.add("Roster sök-POST: omdirigering blockerad (HTTP "+str(status)+")")
            return route.abort()
        if diagnostics:
            if status>=400:
                diagnostics.search_failed=True
                diagnostics.add("Roster sök-POST: HTTP "+str(status))
                if status in (403,429):diagnostics.denial=status
        # No synthetic data and no modified CORS or security response headers.
        return route.fulfill(response=response)
    except Exception as exc:
        if diagnostics:
            diagnostics.search_failed=True
            diagnostics.add("Roster sök-POST: "+type(exc).__name__)
        try:route.abort()
        except Exception:pass
    finally:
        if response is not None:
            try:response.dispose()
            except Exception:pass
ROSTER_CARD="rs-public-meeting-browser-item"
ROSTER_EMPTY="No competitions match your search criteria"
ROSTER_TIMEOUT=60000
ROSTER_EMPTY_GRACE=15000

def roster_list_url(start,end):
    # Filter fields verified by using the public site's own date controls.
    data={"fromDate":start.isoformat(),"toDate":end.isoformat(),"countryCode":"SWE"}
    token=base64.b64encode(json.dumps(data,separators=(",",":")).encode()).decode()
    return ROSTER_LIST+"?"+urlencode({"filter":token})

def diagnostic_target(url):
    """Report only the public provider host/static route, never query or credentials."""
    try:
        u=urlsplit(url)
        host=u.hostname or ""
        if u.scheme!="https" or not re.fullmatch(r"[a-z0-9.-]{1,253}",host) or u.username or u.password:
            return "(adress utelämnad)"
        if host=="rosterathletics.com" or host.endswith(".rosterathletics.com"):
            # Only conventional static endpoint tokens; redact identifiers, encoded
            # segments, and unusually long strings. Never report a URL query/fragment.
            segments=[]
            for segment in u.path.split("/")[:13]:
                if not segment:segments.append("")
                elif (re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_.-]{0,39}",segment)
                      and not re.search(r"\d{4,}|[a-fA-F0-9]{16,}",segment)):
                    segments.append(segment)
                else:segments.append("[maskerat]")
            path="/".join(segments) or "/"
            return "https://"+host+path
        # Third-party script: domain is enough to identify an external dependency.
        return host+" (extern värd, sökväg utelämnad)"
    except (ValueError,TypeError):return "(adress utelämnad)"


class BrowserDiagnostics:
    """Bounded diagnostics: static public route only; no queries, headers or body data."""
    def __init__(self,require_search_response=False):
        self.messages=[];self.denial=None;self.blocked_posts=[]
        self.require_search_response=require_search_response
        self.search_successes=0
        self.begin_list()
    def begin_list(self):
        self.search_attempted=False;self.search_status=None;self.search_failed=False
    def empty_confirmed(self):
        if self.require_search_response:
            return self.search_status is not None and 200<=self.search_status<300 and not self.search_failed
        return not self.blocked_posts and not any(re.search(r"(?:xhr|fetch|JavaScript-fel)",m,re.I) for m in self.messages)
    def add(self,msg):
        if msg not in self.messages and len(self.messages)<10:self.messages.append(msg)
    def blocked(self,req,reason):
        if req.resource_type in ("document","script","xhr","fetch"):
            self.add(f"blockerad {req.method} {req.resource_type} ({reason}) — {diagnostic_target(req.url)}")
            if req.method=="POST" and req.resource_type in ("xhr","fetch"):
                target=diagnostic_target(req.url)
                if target not in self.blocked_posts and len(self.blocked_posts)<10:self.blocked_posts.append(target)
                if req.url==ROSTER_SEARCH_URL:self.search_failed=True
    def response(self,resp):
        req=resp.request
        if getattr(req,"url",None)==ROSTER_SEARCH_URL and req.method=="POST":
            self.search_status=resp.status
            if 200<=resp.status<300:self.search_successes+=1
            else:self.search_failed=True
        if req.resource_type in ("document","script","xhr","fetch") and resp.status>=400:
            self.add(f"HTTP {resp.status} ({req.resource_type})")
            if resp.status in (403,429):self.denial=resp.status
    def failed(self,req):
        if getattr(req,"url",None)==ROSTER_SEARCH_URL and req.method=="POST":self.search_failed=True
        if req.resource_type in ("document","script","xhr","fetch"):
            failure=req.failure or ""
            # Only error codes, never URLs or response contents.
            m=re.search(r"net::ERR_[A-Z_]+",failure)
            if m and m[0]!="net::ERR_BLOCKED_BY_CLIENT":self.add(m[0]+" ("+req.resource_type+")")
    def suffix(self):
        posts=(" Blockerade POST-destinationer: "+"; ".join(self.blocked_posts)+".") if self.blocked_posts else ""
        search=(" Publik sök-POST: HTTP "+str(self.search_status)+".") if self.search_status is not None else ""
        return search+posts+((" Diagnos: "+"; ".join(self.messages)) if self.messages else "")
    def check(self):
        if self.denial:raise ImportErrorDetail(f"Roster: HTTP {self.denial}. Leverantörens åtkomstbegränsning respekteras."+self.suffix())


@contextmanager
def browser_page(client,domain,diagnostics=None):
    # No cookies or login retained; all requests limited to public provider origins.
    if os.getenv("WEB_JS_RENDER","1")!="1":
        raise ImportErrorDetail("JavaScript-rendering är avstängd (WEB_JS_RENDER)")
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH","0")
    try:from playwright.sync_api import sync_playwright
    except ImportError:raise ImportErrorDetail("Playwright saknas; kontrollera Render Build Command") from None
    with sync_playwright() as pw:
        try:browser=pw.chromium.launch(headless=True,timeout=20000)
        except Exception:raise ImportErrorDetail("Chromium kunde inte starta; kontrollera installation, systembibliotek och Render-minne") from None
        try:
            ctx=browser.new_context(user_agent=AGENT,locale="en-US",timezone_id="Europe/Stockholm",service_workers="block",accept_downloads=False)
            def route(r):
                u=urlsplit(r.request.url)
                if roster_search_request(r.request,domain):
                    return forward_roster_search(r,diagnostics)
                allowed=u.scheme=="https" and (u.hostname==domain or (u.hostname or "").endswith("."+domain)) and not u.username and not u.password
                if not allowed or r.request.method not in ("GET","HEAD","OPTIONS") or r.request.resource_type in ("image","font","media"):
                    if diagnostics:diagnostics.blocked(r.request,"extern värd" if not allowed else "metod eller resurstyp")
                    return r.abort()
                # Public navigations only. JavaScript may load its public read-only data.
                if r.request.is_navigation_request():
                    if not client.robot.can_fetch(AGENT,r.request.url) or re.search(r"/(?:entrylist|registration|regeditrequest|participants|results|schedule|search)(?:/|$)",u.path,re.I):
                        if diagnostics:diagnostics.blocked(r.request,"robots.txt eller ej publik tävlingssida")
                        return r.abort()
                    if domain=="rosterathletics.com" and not (u.path=="/" or u.path.startswith("/public/competitions")):return r.abort()
                r.continue_()
            ctx.route("**/*",route)
            page=ctx.new_page();page.set_default_timeout(12000)
            if diagnostics:
                page.on("response",diagnostics.response)
                page.on("requestfailed",diagnostics.failed)
                page.on("pageerror",lambda _:diagnostics.add("JavaScript-fel på sidan"))
            yield page
        finally:browser.close()

def render_wa(client):
    with browser_page(client,"webathletics.se") as p:
        try:
            resp=p.goto(BASES["webathletics"],wait_until="domcontentloaded",timeout=25000)
            if resp and resp.status>=400:raise ImportErrorDetail("WebAthletics Chromium HTTP "+str(resp.status))
            p.get_by_text("Kommande tävlingar",exact=True).wait_for(timeout=20000)
            return p.content()
        except ImportErrorDetail:raise
        except Exception:raise ImportErrorDetail("WebAthletics kalender laddades inte i Chromium inom tidsgränsen. Kontrollera Render-logg, nätverk och robots.txt.") from None

def us_dates(value):
    out=[]
    for m in re.finditer(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b",value):
        try:out.append(date(int(m[3]),int(m[1]),int(m[2])))
        except ValueError:pass
    return out

def roster_deadline(value):
    ds=us_dates(value)
    if not ds:return None
    tm=re.search(r"(\d{1,2}):(\d{2})\s*(AM|PM)",value,re.I)
    if not tm:return stamp(ds[0])
    hour=int(tm[1])%12+(12 if tm[3].upper()=="PM" else 0)
    return datetime(ds[0].year,ds[0].month,ds[0].day,hour,int(tm[2])).strftime("%Y-%m-%d %H:%M:%S")

def roster_classes(rows):
    if not rows:return []
    header=[str(x).strip().upper() for x in rows[0]]
    if any(x not in header for x in ("NAME","GENDER","AGE GROUP")):return []
    result={}
    translations={"High Jump":"Höjd","Long Jump":"Längd","Pole Vault":"Stav","Triple Jump":"Tresteg","Shot Put":"Kula","Discus Throw":"Diskus","Javelin Throw":"Spjut","Hammer Throw":"Slägga"}
    for row in rows[1:]:
        def val(key):
            return str(row[header.index(key)]).strip() if key in header and header.index(key)<len(row) else ""
        gender={"Men":"P","Women":"F","Male":"P","Female":"F"}.get(val("GENDER"))
        if not gender:continue
        age_group=val("AGE GROUP")
        if age_group=="Senior":name="MS" if gender=="P" else "KS";age=None
        else:
            m=re.fullmatch(r"(\d{1,2}) years",age_group)
            u=re.fullmatch(r"U(\d{1,2})",age_group)
            v=re.fullmatch(r"(?:Masters )?[MW](\d{2})",age_group)
            if m:age=int(m[1]);name=gender+str(age)
            elif u:age=int(u[1])-1;name=gender+str(age)
            elif v:age=int(v[1]);name=("M" if gender=="P" else "K")+str(age)
            else:continue
        event=val("NAME")
        if not event or re.match(r"\d+\s*[x×]",event) or val("REGISTRATION").casefold() in ("excluded","closed","pending"):continue
        event=translations.get(event,event)
        days=us_dates(val("DAY"));day=days[0].isoformat() if days else None
        # SEK 0 may mean the organizer invoices separately; never treat it as free.
        price=re.fullmatch(r"SEK\s+(\d+)(?:[.,]00)?",val("PRICE"),re.I)
        reported=int(price[1]) if price else None
        cl=result.setdefault(name,{"name":name,"gender":gender,"age":age,"events":[]})
        if any(e["name"]==event and e.get("day")==day for e in cl["events"]):continue
        # All prices require admin confirmation, even when a positive value is displayed.
        cl["events"].append({"name":event,"day":day,"fee":None,"late_fee":None,"source_price":reported})
    for cl in result.values():
        duplicates={e["name"] for e in cl["events"] if sum(x["name"]==e["name"] for x in cl["events"])>1}
        for e in cl["events"]:
            if e["name"] in duplicates:e["name"]+=" ("+str(e["day"] or "dag okänd")+")"
    return list(result.values())

def roster_cards(cards,today):
    selected=[]
    for c in cards:
        dates=us_dates(c["date"])
        if not dates or not today<=dates[0]<=import_end(today):continue
        if not re.search(r"(?:,\s*|^)(?:Sweden|Sverige)$",c["country"],re.I) or c.get("cancelled"):continue
        if not c["name"]:continue
        selected.append(dict(c,start=dates[0],end=dates[-1]))
    return selected

def roster_read_list(p,client,start,end,diag):
    url=roster_list_url(start,end)
    if not client.robot.can_fetch(AGENT,url):raise ImportErrorDetail("Roster: robots.txt tillåter inte den filtrerade kalendern")
    stage="navigation"
    diag.begin_list()
    try:
        resp=p.goto(url,wait_until="domcontentloaded",timeout=ROSTER_TIMEOUT)
        if resp and resp.status>=400:
            raise ImportErrorDetail("Roster: kalendersidan gav HTTP "+str(resp.status))
        stage="sökfilter"
        # Wait for the Angular application to actually initialize, not just its HTML shell.
        p.get_by_placeholder("Country",exact=True).wait_for(timeout=ROSTER_TIMEOUT)
        # Consent is optional; do not time out if the notice is absent.
        consent=p.get_by_role("button",name=re.compile(r"^(Accept|Accept all)$",re.I))
        if consent.count() and consent.first.is_visible():consent.first.click(timeout=5000)
        p.wait_for_function(r"""expected=>{
          const val=(ph)=>document.querySelector('input[placeholder="'+ph+'"]')?.value;
          const norm=(s)=>{const a=(s||'').match(/^(\d{1,2})\/(\d{1,2})\/(\d{4})$/);
              return a ? a[3]+'-'+a[1].padStart(2,'0')+'-'+a[2].padStart(2,'0') : s;};
          return val('Country')==='Sweden' && norm(val('From date'))===expected[0] && norm(val('To date'))===expected[1];
        }""",arg=[start.isoformat(),end.isoformat()],timeout=ROSTER_TIMEOUT)
        stage="sökresultat"
        p.locator(ROSTER_CARD).first.or_(p.get_by_text(ROSTER_EMPTY,exact=True)).first.wait_for(timeout=ROSTER_TIMEOUT)
        diag.check()
        # The Angular UI briefly renders "No competitions match your search
        # criteria" before its asynchronous response arrives (observed live).
        # Never accept that initial placeholder as a completed search.
        if not p.locator(ROSTER_CARD).count():
            from playwright.sync_api import TimeoutError as PlaywrightTimeout
            try:p.locator(ROSTER_CARD).first.wait_for(timeout=ROSTER_EMPTY_GRACE)
            except PlaywrightTimeout:pass
            diag.check()
        cards=p.locator(ROSTER_CARD).evaluate_all(r"""els=>els.map(e=>({name:e.querySelector('.meeting-name')?.textContent.trim()||'',date:e.querySelector('.date-time')?.textContent.trim()||'',country:e.querySelector('.country')?.textContent.trim()||'',cancelled:!!e.querySelector('.cancelled')||/\bCANCELED\b/i.test(e.innerText)}))""")
        if not cards:
            if p.get_by_text(ROSTER_EMPTY,exact=True).is_visible():
                if not diag.empty_confirmed():
                    raise ImportErrorDetail("Roster: tomt resultat samtidigt som dataanrop eller JavaScript gav fel; kan inte verifiera noll träffar."+diag.suffix())
                return [],False
            raise ImportErrorDetail("Roster: resultatlistan saknar både tävlingskort och bekräftat tomt resultat")
        if not any(c["name"] and c["date"] and c["country"] for c in cards):
            raise ImportErrorDetail("Roster: tävlingskortens struktur har ändrats")
        body=p.locator("body").inner_text()
        m=re.search(r"(\d+)\s+to\s+(\d+)\s+of\s+(\d+)",body)
        paginated=bool(m and int(m[3])>len(cards)) or len(cards)>=15
        return cards,paginated
    except ImportErrorDetail:raise
    except Exception as exc:
        diag.check()
        raise ImportErrorDetail("Roster: "+stage+" kunde inte laddas ("+type(exc).__name__+")."+diag.suffix()+" Kontrollera Render-logg, nätverk och tillåtelse.") from None

def roster_collect(read_list,today,limit=24,stats=None):
    """Split overfull date ranges instead of relying on the site's default recent page."""
    pending=[(today,import_end(today))];found={};scans=0;incomplete=False
    while pending:
        if scans>=limit:incomplete=True;break
        start,end=pending.pop(0)
        cards,paged=read_list(start,end);scans+=1
        if stats is not None:stats["raw_cards"]=stats.get("raw_cards",0)+len(cards)
        if paged and start<end:
            mid=start+(end-start)//2
            pending[0:0]=[(start,mid),(mid+timedelta(days=1),end)]
            # Keep visible candidates as a safety net if the scan limit is reached.
        elif paged:incomplete=True
        for c in roster_cards(cards,today):
            if not start<=c["start"]<=end:continue
            key=(c["name"],c["date"],c["country"])
            found[key]=(c,start,end)
    return sorted(found.values(),key=lambda x:(x[0]["start"],x[0]["name"])),scans,incomplete

def roster_read_details(p,c,diag):
    # The About tab exists even for meets with no published registration/events.
    p.get_by_role("button",name="About",exact=True).wait_for(timeout=30000)
    diag.check()
    url=p.url;u=urlsplit(url)
    code=(parse_qs(u.query).get("id") or [""])[0]
    if u.hostname!="meets.rosterathletics.com" or not u.path.startswith("/public/competitions/details") or not re.fullmatch(r"\d+",code):
        raise ImportErrorDetail("Roster: tävlings-ID saknas")
    lines=[x.strip() for x in p.locator("body").inner_text().splitlines() if x.strip()]
    def after(label):
        return lines[lines.index(label)+1] if label in lines and lines.index(label)+1<len(lines) else ""
    ordinary=roster_deadline(after("REGISTRATION DEADLINE"));organizer=after("ORGANIZER")
    classes=[];program_issue=""
    events=p.get_by_role("button",name="Events",exact=True)
    if events.count() and events.first.is_visible() and events.first.is_enabled():
        try:
            events.first.click()
            p.locator("table").first.wait_for(timeout=15000)
            rows=p.locator("table").first.locator("tr").evaluate_all("els=>els.map(r=>Array.from(r.querySelectorAll('th,td')).map(c=>c.innerText.trim()))")
            classes=roster_classes(rows)
            if not classes:program_issue="oläsbart"
        except Exception:
            diag.check();program_issue="oläsbart"
    else:program_issue="saknas"
    city=c["country"].rsplit(",",1)[0].strip()
    issue=("Granska program och avgifter; Roster kan visa 0 kr när klubb faktureras separat." if classes else "Grenprogram saknas eller kunde inte läsas; komplettera manuellt eller välj egen anmälan.")
    return dict(code=code,name=c["name"],date=c["start"].isoformat(),classes=classes,url=url,meta={"city":city,"organizer":organizer,"countryShort":"SWE","endDate":c["end"].isoformat(),"lastOrdinaryEntry":ordinary,"lastLateEntry":None,"urlEntry":url,"issue":issue,"program_incomplete":not bool(classes)}),program_issue

def roster_items(client,today):
    items=[];notes=[];errors=0;diag=BrowserDiagnostics(require_search_response=True)
    with browser_page(client,"rosterathletics.com",diag) as p:
        delay=max(1.0,client.robot.crawl_delay(AGENT) or client.robot.crawl_delay("*") or 0)
        if delay>60:raise ImportErrorDetail("Roster: robots.txt kräver längre intervall än importen stödjer")
        last=0
        def open_list(start,end):
            nonlocal last
            diag.check()
            time.sleep(max(0,delay-(time.monotonic()-last)));last=time.monotonic()
            return roster_read_list(p,client,start,end,diag)
        stats={}
        selected,scans,incomplete=roster_collect(open_list,today,stats=stats)
        notes.append(f"{stats.get('raw_cards',0)} lästa kort, {len(selected)} svenska tävlingar i perioden {today.isoformat()}–{import_end(today).isoformat()}; {scans} sökningar")
        if not selected:
            notes.append("Inga godkända tävlingskort; jämför med Rosters publika kalender")
        missing_program=0
        if incomplete or len(selected)>60:
            notes.append("Ofullständig period: fler tävlingar kan finnas; komplettera manuellt")
            errors+=1
        for c,start,end in selected[:60]:
            try:
                open_list(start,end)
                card=p.locator(ROSTER_CARD).filter(has=p.get_by_text(c["name"],exact=True)).filter(has_text=re.compile(r"\s+".join(re.escape(x) for x in c["date"].split()))).filter(has_text=c["country"])
                if card.count()!=1:raise ImportErrorDetail("Tävlingens namn och datum är inte entydiga")
                time.sleep(delay)
                card.locator(".meeting-name").click()
                item,program_issue=roster_read_details(p,c,diag)
                if program_issue:
                    missing_program+=1
                    if program_issue!="saknas":errors+=1
                items.append(item)
            except Exception as exc:
                diag.check()
                errors+=1
                if len(notes)<6:notes.append("Tävlingskort kunde inte läsas: "+(str(exc) if isinstance(exc,ImportErrorDetail) else type(exc).__name__))
        notes.append(f"{len(items)} tävlingar med lästa detalj-ID; {missing_program} behöver kompletterat grenprogram")
        notes.append(f"{diag.search_successes} lyckade publika sök-POST (HTTP 2xx); sessionsåterställning och övriga POST blockeras")
        if errors and diag.messages:notes.append(diag.suffix().strip())
    return items,notes,errors
