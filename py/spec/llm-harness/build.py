# Assembles llm.md from llm.tmpl.md: @@SRC a-b@@ -> verbatim index.html lines a..b; @@SCH name@@ -> JSON of that schema.
import json, re, sys
here = sys.argv[1]
src = open('/home/user/fanfic_fix2/index.html', encoding='utf-8').read().split('\n')
sch = json.load(open(here + '/sch.json', encoding='utf-8'))
tmpl = open(here + '/llm.tmpl.md', encoding='utf-8').read()
def rep_src(m):
    a, b = int(m.group(1)), int(m.group(2))
    body = '\n'.join(src[a - 1:b])
    assert '~~~~' not in body
    return f'Verbatim, index.html lines {a}-{b}:\n\n~~~~js\n{body}\n~~~~'
def rep_sch(m):
    return json.dumps(sch[m.group(1)], ensure_ascii=False, separators=(',', ':'))
out = re.sub(r'@@SRC (\d+)-(\d+)@@', rep_src, tmpl)
out = re.sub(r'@@SCH (\w+)@@', rep_sch, out)
assert '@@' not in out
open(sys.argv[2], 'w', encoding='utf-8').write(out)
print(len(out.split('\n')), 'lines')
