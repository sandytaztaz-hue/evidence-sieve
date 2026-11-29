import sys,json,re,math
R=re.compile(r'[a-z0-9]+')
S=set('a an the is are was were be been being what how why when where which who whom whose do does did have has had will would can could should may might i you he she it we they this that these those of in on at to for with by from as and or not no so if then than but my your his her its our their me him us them there here about into over under after before between through during any some off out up down chapter open go use'.split())
def m(w):
 if len(w)>4 and w.endswith('ies'):return w[:-3]+'y'
 if len(w)>3 and w.endswith('ing'):return w[:-3]
 if len(w)>3 and w.endswith('ed'):return w[:-2]
 if len(w)>5 and w.endswith(('sses','xes','zes','ches','shes')):return w[:-2]
 if len(w)>4 and w.endswith('s') and not w.endswith(('es','ss','us')):return w[:-1]
 return w
def d(a,b):
 if a==b:return 1
 if abs(len(a)-len(b))>1:return 0
 if len(a)==len(b):
  x=[i for i,(p,q) in enumerate(zip(a,b)) if p!=q]
  return len(x)==1 or len(x)==2 and x[1]==x[0]+1 and a[x[0]]==b[x[1]] and a[x[1]]==b[x[0]]
 if len(a)>len(b):a,b=b,a
 i=j=c=0
 while i<len(a) and j<len(b):
  if a[i]==b[j]:i+=1;j+=1
  else:j+=1;c+=1
  if c>1:return 0
 return 1
def p(a,b):
 n=0
 for x,y in zip(a,b):
  if x!=y:break
  n+=1
 return n
D=json.load(open(sys.argv[1]));Q=D['request'];U=Q['user'];G=Q['scope'] or []
V=[m(t) for t in R.findall(Q['query'].lower())]
P={m(t.lower()) for i,t in enumerate(R.findall(Q['query'])) if any(c.isupper() for c in t[1:]) or i>0 and t[0].isupper()}
T=sorted({s for s in V if s not in S and len(s)>=2})
E=D['events'];B={e['id']:e for e in E}
def k(a):
 c=a.get('scope')
 if not c:return 1
 if 'user:universal' in c:return 0
 return 1 if not G else bool(set(c)&set(G))
def g(e,a,pn=0):
 if e['owner']!=U:return 0
 if not k(a):return 0
 if a.get('epistemic_status') not in ('active',None):return 0
 if a.get('superseded_by') or a.get('resolved_at'):return 0
 if a.get('type')=='open_question':return 0
 return pn or not a.get('pinned')
def f(s):return [m(t) for t in R.findall((s or '').lower())]
X=[]
for e in E:
 a=e.get('attributes') or {}
 X.append((e,a,{'c':f(e.get('content','')),'n':f(a.get('canonical_name','') or ''),'a':f(' '.join(a.get('aliases') or [])),'t':f(a.get('type','') or '')}))
L=[x for x in X if g(x[0],x[1])]
N=len(L);F={}
for e,a,o in L:
 for t in set(o['c'])|set(o['n'])|set(o['a'])|set(o['t']):F[t]=F.get(t,0)+1
A={y:sum(len(o[y]) for e,a,o in L)/max(1,N) for y in 'cnat'}
def i(t):
 z=F.get(t,0)
 return math.log(1+(N-z+.5)/(z+.5)) if N else 0
W={'c':1,'n':2.5,'a':2,'t':.25}
def b(o):
 s=0;A1=set(o['c'])|set(o['n'])|set(o['a'])|set(o['t']);N1=set(o['n'])|set(o['a']);S1=sorted(A1)
 for t in T:
  if t in A1:u=t;h=1
  else:
   u=None
   for v in S1:
    if len(v)>2 and len(t)>2 and d(t,v) and p(t,v)>1:
     u=v;h=1 if v in N1 else .6;break
   if u is None:continue
   s+=.7*i(u)*h;continue
  v=i(u)
  if v<=0:continue
  for y in 'cnat':
   c=o[y].count(u)
   if c:
    l=len(o[y]);z=A[y] or 1
    s+=h*W[y]*v*c*2.2/(c+1.2*(.25+.75*l/z))
 return s
C={e['id']:b(o) for e,a,o in X}
for e,a,o in X:
 n=set(o['n'])|set(o['a'])
 for q in P:
  if q in n:C[e['id']]+=1
for e,a,o in X:
 s=a.get('superseded_by')
 if s and C[e['id']]>0:
  c=s;z=0
  while c in B and z<5:
   n=B[c].get('attributes') or {}
   if g(B[c],n):C[c]=C.get(c,0)+C[e['id']];break
   c=n.get('superseded_by');z+=1
   if not c:break
Y=[(C[e['id']],e) for e,a,o in L]
M=Q.get('budget',{}).get('maxBeliefs')
if M is not None:
 n=sum(1 for e,a,o in X if a.get('pinned') and g(e,a,1))
 n=M-n
 if n<=0:Y=[]
 else:Y.sort(key=lambda x:-x[0]);Y=Y[:n]
K=[x for x in Y if x[0]>=1.4]
if not K and Y:
 Y.sort(key=lambda x:(-x[0],x[1]['sequence']))
 if Y[0][0]>=1:K=[Y[0]]
K.sort(key=lambda x:(-x[0],x[1]['sequence']))
O=[e['id'] for s,e in K[:Q.get('budget',{}).get('top_k',10)]]
if not O:
 Z=set('a an the is are was were be been being what how why when where which who whom whose do does did have has had will would can could should may might i you he she it we they this that these those my your his her its our their me him us them there here and or not no so if then than but about into over under after before between through during s t m d ve ll re'.split())
 R2=set(t for t in R.findall(Q['query'].lower()) if t not in Z)
 b2=None;v=0
 for e in E:
  if e.get('attributes') or {}:continue
  o=len(R2&set(R.findall((e.get('content','') or '').lower())))
  if o>v:v=o;b2=e
 if b2 is not None:O=[b2['id']]
json.dump(O,open(sys.argv[2],'w'))
