"""Optional Chromium rendering of public calendars (no login or entries)."""
import os,re
from contextlib import contextmanager
from datetime import datetime,date,timedelta
from urllib.parse import urlsplit,parse_qs
from easyrecord import import_end
from webcalendar import AGENT,ImportErrorDetail,BASES,stamp, safe_failure

ROSTER_FILTER="https://meets.rosterathletics.com/public/competitions?filter=eyJjb3VudHJ5Q29kZSI6IlNXRSJ9"

@contextmanager
def browser_page(client,domain):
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
                allowed=u.scheme=="https" and (u.hostname==domain or (u.hostname or "").endswith("."+domain)) and not u.username and not u.password
                if not allowed or r.request.method not in ("GET","HEAD") or r.request.resource_type in ("image","font","media"):
                    return r.abort()
                # Public navigations only. JavaScript may load its public read-only data.
                if r.request.is_navigation_request():
                    if not client.robot.can_fetch(AGENT,r.request.url) or re.search(r"/(?:entrylist|registration|regeditrequest|participants|results|schedule|search)(?:/|$)",u.path,re.I):
                        return r.abort()
                    if domain=="rosterathletics.com" and not (u.path=="/" or u.path.startswith("/public/competitions")):return r.abort()
                r.continue_()
            ctx.route("**/*",route)
            page=ctx.new_page();page.set_default_timeout(12000)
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
        if not re.search(r"(?:,\s*|^)Sweden$",c["country"],re.I) or c.get("cancelled"):continue
        if not c["name"]:continue
        selected.append(dict(c,start=dates[0],end=dates[-1]))
    return selected

def roster_items(client,today):
    items=[];notes=[];errors=0
    # Only the last (most recent/upcoming) page of Swedish results is used;
    # if it is full of future events, explicitly warn that more may exist.
    with browser_page(client,"rosterathletics.com") as p:
        def open_list():
            p.goto(ROSTER_FILTER,wait_until="domcontentloaded",timeout=25000)
            consent=p.get_by_role("button",name="Accept",exact=True)
            try:
                consent.wait_for(timeout=2500)
                consent.click()
            except Exception:pass
            p.locator("rs-public-meeting-browser-item").first.wait_for(timeout=20000)
            if p.get_by_placeholder("Country",exact=True).input_value()!="Sweden":
                raise ImportErrorDetail("Roster: Sverige-filtret kunde inte verifieras")
        try:
            open_list()
            cards=p.locator("rs-public-meeting-browser-item").evaluate_all("""els=>els.map(e=>({name:e.querySelector('.meeting-name')?.textContent.trim()||'',date:e.querySelector('.date-time')?.textContent.trim()||'',country:e.querySelector('.country')?.textContent.trim()||'',cancelled:!!e.querySelector('.cancelled')}))""")
            selected=roster_cards(cards,today)
            notes.append(str(len(selected))+" svenska kommande kort på senaste resultatsidan")
            if len(selected)==len(cards) and len(cards)>=15:notes.append("Fler sidor kan innehålla framtida tävlingar; kontrollera sökningen manuellt")
            for idx,c in enumerate(selected[:30]):
                try:
                    if idx:open_list()
                    card=p.locator("rs-public-meeting-browser-item").filter(has=p.get_by_text(c["name"],exact=True))
                    if card.count()!=1:raise ImportErrorDetail("Tävlingens namn är inte entydigt")
                    card.locator(".meeting-name").click()
                    p.get_by_role("button",name="Events",exact=True).wait_for(timeout=15000)
                    url=p.url;u=urlsplit(url)
                    code=(parse_qs(u.query).get("id") or [""])[0]
                    if u.hostname!="meets.rosterathletics.com" or not re.fullmatch(r"\d+",code):raise ImportErrorDetail("Roster: tävlings-ID saknas")
                    lines=[x.strip() for x in p.locator("body").inner_text().splitlines() if x.strip()]
                    def after(label):
                        return lines[lines.index(label)+1] if label in lines and lines.index(label)+1<len(lines) else ""
                    ordinary=roster_deadline(after("REGISTRATION DEADLINE"))
                    organizer=after("ORGANIZER")
                    p.get_by_role("button",name="Events",exact=True).click()
                    classes=[]
                    try:
                        p.locator("table").first.wait_for(timeout=8000)
                        rows=p.locator("table").first.locator("tr").evaluate_all("els=>els.map(r=>Array.from(r.querySelectorAll('th,td')).map(c=>c.innerText.trim()))")
                        classes=roster_classes(rows)
                    except Exception:notes.append("Grenprogram saknas för ID "+code)
                    city=c["country"].rsplit(",",1)[0].strip()
                    items.append(dict(code=code,name=c["name"],date=c["start"].isoformat(),classes=classes,url=url,meta={"city":city,"organizer":organizer,"countryShort":"SWE","endDate":c["end"].isoformat(),"lastOrdinaryEntry":ordinary,"lastLateEntry":None,"urlEntry":url,"issue":"Granska program och avgifter; Roster kan visa 0 kr när klubb faktureras separat."}))
                except Exception as exc:
                    errors+=1
                    if len(notes)<6:notes.append("Tävlingskort kunde inte läsas: "+(str(exc) if isinstance(exc,ImportErrorDetail) else type(exc).__name__))
        except ImportErrorDetail:raise
        except Exception:raise ImportErrorDetail("Roster Athletics: den svenska söklistan laddades inte i Chromium. Kontrollera nätverk, tillåtelse och Render-logg.") from None
    return items,notes,errors
