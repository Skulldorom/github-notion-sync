import json, os, time, logging, datetime, urllib.request, urllib.error, urllib.parse, re, uuid

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
LOG = logging.getLogger('sync')
def source_id():
    try:
        return str(uuid.UUID(os.environ.get('NOTION_DATA_SOURCE_ID', '')))
    except (ValueError, AttributeError):
        raise RuntimeError('NOTION_DATA_SOURCE_ID must be a valid data source UUID') from None

def github_token(repo):
    owner = repo.split('/')[0].lower()
    try:
        tokens = json.loads(os.getenv('GITHUB_TOKENS_JSON') or '{}')
        if not isinstance(tokens, dict):
            raise ValueError
        mapped = {}
        for key, value in tokens.items():
            if not re.fullmatch(r'[A-Za-z0-9_.-]+', key) or not isinstance(value, str) or not value.strip() or key.lower() in mapped:
                raise ValueError
            mapped[key.lower()] = value
    except (ValueError, TypeError):
        raise RuntimeError('GITHUB_TOKENS_JSON must map unique owner names to nonempty tokens') from None
    token = mapped.get(owner) or os.getenv('GITHUB_TOKEN')
    if not token:
        raise RuntimeError(f'No GitHub token configured for {owner}')
    return token

def request(method, url, token, body=None, notion=False):
    headers = {'Authorization': 'Bearer '+token, 'Accept':'application/json', 'User-Agent':'github-notion-sync'}
    if notion: headers.update({'Notion-Version':'2025-09-03','Content-Type':'application/json'})
    else: headers.update({'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'})
    req = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=40) as response:
            result = json.load(response)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'{method} {urllib.parse.urlsplit(url).netloc} HTTP {e.code}') from None
    finally:
        if notion: time.sleep(.36)
    return result

def notion(method, path, body=None):
    return request(method, 'https://api.notion.com/v1/'+path, os.environ['NOTION_TOKEN'], body, True)

def github(repo, path, params=None):
    token = github_token(repo)
    url='https://api.github.com/repos/'+repo+'/'+path
    if params: url+='?'+urllib.parse.urlencode(params)
    return request('GET',url,token)

def rows():
    result={}; cursor=None; seen=set(); page_number=0
    while True:
        body={'page_size':100}
        if cursor: body['start_cursor']=cursor
        data=notion('POST',f'data_sources/{source_id()}/query',body)
        page_number+=1
        LOG.info('Notion query page=%d rows=%d',page_number,len(data['results']))
        for page in data['results']:
            url=page['properties']['GitHub link']['url']
            if not url: continue
            key=url.lower().rstrip('/')
            if key in result: raise RuntimeError('Duplicate GitHub link in Notion; resolve before syncing')
            result[key]=page
        if not data['has_more']: return result
        cursor=data['next_cursor']
        if not cursor or cursor in seen: raise RuntimeError('Invalid Notion cursor')
        seen.add(cursor)

def text_prop(value, kind='rich_text'):
    value=str(value or '')
    return {kind:[{'text':{'content':value[i:i+2000]}} for i in range(0,len(value),2000)]}

def label_property(labels, kind):
    names = sorted({label['name'] for label in labels})
    if kind == 'rich_text':
        return text_prop(', '.join(names))
    if kind == 'multi_select':
        # Notion option names cannot contain commas. Escape percent first.
        return {'multi_select': [{'name': name.replace('%', '%25').replace(',', '%2C')} for name in names]}
    raise RuntimeError('Labels must be rich_text or multi_select')

def label_kind():
    schema = notion('GET', f'data_sources/{source_id()}')
    kind = schema.get('properties', {}).get('Labels', {}).get('type')
    if kind not in ('rich_text', 'multi_select'):
        raise RuntimeError('Labels must be rich_text or multi_select')
    return kind

def properties(issue, repo, labels_kind='rich_text'):
    return {'Issue':text_prop(issue['title'],'title'),'Repository':text_prop(repo),'Issue number':{'number':issue['number']},'GitHub link':{'url':issue['html_url']},'GitHub status':{'select':{'name':{'open':'Open','closed':'Closed'}[issue['state']]}},'Labels':label_property(issue['labels'], labels_kind),'GitHub updated':{'date':{'start':issue['updated_at']}}}

def normalized(p):
    if 'multi_select' in p: return tuple(sorted(x['name'] for x in p['multi_select']))
    if 'title' in p: return ''.join(x.get('plain_text',x.get('text',{}).get('content','')) for x in p['title'])
    if 'rich_text' in p: return ''.join(x.get('plain_text',x.get('text',{}).get('content','')) for x in p['rich_text'])
    if 'select' in p: return (p['select'] or {}).get('name')
    if 'date' in p: return (p['date'] or {}).get('start','').replace('+00:00','Z').replace('.000Z','Z')
    if 'url' in p: return p['url']
    return p.get('number')

def changes(page, desired):
    return {k:v for k,v in desired.items() if normalized(page['properties'][k])!=normalized(v)}

def open_issues(repo):
    page=1
    while True:
        batch=github(repo,'issues',{'state':'open','per_page':100,'page':page})
        if not isinstance(batch,list): raise RuntimeError('Unexpected GitHub list response')
        for issue in batch:
            if 'pull_request' not in issue: yield issue
        if len(batch)<100: return
        page+=1

def cycle(dry=False):
    started=time.monotonic()
    LOG.info('Sync cycle started dry_run=%s',dry)
    configured=[r.strip() for r in os.environ['GITHUB_REPOSITORIES'].split(',') if r.strip()]
    if not configured: raise RuntimeError('Empty repository allowlist')
    if any(not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+',r) for r in configured):
        raise RuntimeError('Invalid repository name')
    configured=list(dict.fromkeys(configured))
    LOG.info('Configured repositories=%d; querying Notion data source',len(configured))
    labels_kind=label_kind()
    existing=rows()
    LOG.info('Notion connection verified; tracked issues=%d',len(existing))
    created=updated=unchanged=0; failures=0
    for index,repo in enumerate(configured,1):
        before=(created,updated,unchanged)
        repo_started=time.monotonic()
        LOG.info('Repository %d/%d %s: fetching open issues',index,len(configured),repo)
        try:
            current={i['html_url'].lower():i for i in open_issues(repo)}
            LOG.info('%s: fetched open issues=%d; checking tracked issues',repo,len(current))
            prefix=f'https://github.com/{repo}/issues/'.lower()
            for key,page in existing.items():
                if key.startswith(prefix) and key not in current:
                    number=key[len(prefix):]
                    if not number.isdigit(): continue
                    if normalized(page['properties']['GitHub status'])=='Closed': continue
                    issue=github(repo,'issues/'+number)
                    if 'pull_request' not in issue and issue['html_url'].lower()==key: current[key]=issue
            LOG.info('%s: reconciling issues=%d',repo,len(current))
            for position,(key,issue) in enumerate(current.items(),1):
                if position%25==0: LOG.info('%s: processing %d/%d',repo,position,len(current))
                desired=properties(issue,repo,labels_kind)
                if key in existing:
                    delta=changes(existing[key],desired)
                    if delta:
                        if not dry: notion('PATCH','pages/'+existing[key]['id'],{'properties':delta})
                        updated+=1
                    else:
                        unchanged+=1
                elif issue['state']=='open':
                    if not dry:
                        page=notion('POST','pages',{'parent':{'type':'data_source_id','data_source_id':source_id()},'properties':{**desired,'Planning status':{'select':{'name':'Backlog'}},'Work next':{'checkbox':False}}})
                        existing[key]=page
                    created+=1
            LOG.info('%s: complete created=%d updated=%d unchanged=%d duration=%.1fs',repo,created-before[0],updated-before[1],unchanged-before[2],time.monotonic()-repo_started)
        except Exception as exc:
            failures+=1; LOG.error('%s: %s',repo,type(exc).__name__+' '+str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__)
    LOG.info('Sync cycle complete dry_run=%s created=%d updated=%d unchanged=%d failed_repositories=%d duration=%.1fs',dry,created,updated,unchanged,failures,time.monotonic()-started)
    return failures==0

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(); parser.add_argument('--once',action='store_true'); parser.add_argument('--dry-run',action='store_true'); args=parser.parse_args()
    LOG.info('GitHub Notion sync starting dry_run=%s once=%s',args.dry_run,args.once)
    try:
        interval=int(os.getenv('SYNC_INTERVAL_SECONDS','900'))
    except ValueError:
        raise SystemExit('SYNC_INTERVAL_SECONDS must be an integer') from None
    if interval<60: raise SystemExit('Minimum interval is 60 seconds')
    LOG.info('Sync interval=%ds; first cycle starts immediately',interval)
    while True:
        try: ok=cycle(args.dry_run)
        except Exception as exc: LOG.error('Cycle failed: %s',str(exc) if isinstance(exc,RuntimeError) else type(exc).__name__); ok=False
        if args.once or args.dry_run: raise SystemExit(0 if ok else 1)
        next_sync=datetime.datetime.now(datetime.timezone.utc)+datetime.timedelta(seconds=interval)
        LOG.info('Next sync in %ds at %s',interval,next_sync.isoformat(timespec='seconds'))
        time.sleep(interval)
