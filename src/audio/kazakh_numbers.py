"""Deterministic Kazakh number verbalization for human-readable narration.

Numeric JSON indices and ASR timing fields must never be passed through this
function. Two-field colon values are read as media timestamps (minutes:seconds).
"""
import re

ONES = ('нөл','бір','екі','үш','төрт','бес','алты','жеті','сегіз','тоғыз')
TENS = ('','он','жиырма','отыз','қырық','елу','алпыс','жетпіс','сексен','тоқсан')
SCALES = ('','мың','миллион','миллиард','триллион','квадриллион')
ORDINALS = {'нөл':'нөлінші','бір':'бірінші','екі':'екінші','үш':'үшінші','төрт':'төртінші','бес':'бесінші','алты':'алтыншы','жеті':'жетінші','сегіз':'сегізінші','тоғыз':'тоғызыншы','он':'оныншы','жиырма':'жиырмасыншы','отыз':'отызыншы','қырық':'қырқыншы','елу':'елуінші','алпыс':'алпысыншы','жетпіс':'жетпісінші','сексен':'сексенінші','тоқсан':'тоқсаныншы','жүз':'жүзінші','мың':'мыңыншы','миллион':'миллионыншы','миллиард':'миллиардыншы','триллион':'триллионыншы','квадриллион':'квадриллионыншы'}
MONTHS = ('','қаңтар','ақпан','наурыз','сәуір','мамыр','маусым','шілде','тамыз','қыркүйек','қазан','қараша','желтоқсан')


def integer_words(number):
    n = int(number)
    if n < 0: return 'минус ' + integer_words(-n)
    if n == 0: return ONES[0]
    if n >= 1000 ** len(SCALES): return ' '.join(ONES[int(c)] for c in str(n))
    groups=[];index=0
    while n:
        group=n%1000;n//=1000
        if group:
            words=[];hundreds,remainder=divmod(group,100)
            if hundreds: words.extend(([ONES[hundreds]] if hundreds>1 else [])+['жүз'])
            tens,ones=divmod(remainder,10)
            if tens:words.append(TENS[tens])
            if ones:words.append(ONES[ones])
            if index:
                if index==1 and group==1:words=[]
                words.append(SCALES[index])
            groups.append(' '.join(words))
        index+=1
    return ' '.join(reversed(groups))


def ordinal_words(number):
    words=integer_words(number).split();words[-1]=ORDINALS[words[-1]]
    return ' '.join(words)


def decimal_words(value):
    sign=''
    if value.startswith(('-', '−', '+')):
        sign='плюс ' if value[0]=='+' else 'минус ';value=value[1:]
    parts=re.split(r'[.,]',value)
    if len(parts)==1:return sign+integer_words(value)
    whole,fraction=parts
    denominators={1:'оннан',2:'жүзден',3:'мыңнан',4:'он мыңнан',5:'жүз мыңнан',6:'миллионнан'}
    if len(fraction)>6:return sign+integer_words(whole)+' үтір '+' '.join(ONES[int(c)] for c in fraction)
    return sign+integer_words(whole)+' бүтін '+denominators[len(fraction)]+' '+integer_words(fraction)


def normalize_tts_text(text):
    text=str(text).strip()
    # Grouped thousands; require groups of exactly three digits.
    text=re.sub(r'(?<!\d)\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?!\d)',lambda m:re.sub(r'\s','',m[0]),text)
    def date(m):
        day,month,year=map(int,m.groups())
        if 1<=day<=31 and 1<=month<=12:return f'{ordinal_words(year)} жылғы {integer_words(day)} {MONTHS[month]}'
        return ' '.join(integer_words(n) for n in (day,month,year))
    text=re.sub(r'(?<!\d)(\d{1,2})[./](\d{1,2})[./](\d{4})(?!\d)',date,text)
    text=re.sub(r'(?<!\d)(\d{4})-(\d{2})-(\d{2})(?!\d)',lambda m: f'{ordinal_words(m[1])} жылғы {integer_words(m[3])} {MONTHS[int(m[2])]}' if 1<=int(m[2])<=12 and 1<=int(m[3])<=31 else ' '.join(integer_words(g) for g in m.groups()),text)
    def timestamp(m):
        parts=m[0].split(':');units=('сағат','минут','секунд')[-len(parts):]
        return ' '.join(f'{integer_words(v)} {unit}' for v,unit in zip(parts,units))
    text=re.sub(r'(?<!\d)\d{1,3}:\d{2}(?::\d{2})?(?!\d)',timestamp,text)
    text=re.sub(r'(?<!\d)(\d+)[-‑](?:ыншы|інші|ншы|нші|шы|ші)(?=\b)',lambda m:ordinal_words(m[1]),text)
    text=re.sub(r'(?<!\d)(\d+)[-‑](?=[А-Яа-яӘәҒғҚқҢңӨөҰұҮүҺһІі])',lambda m:ordinal_words(m[1])+' ' if re.match(r'(?:сәт|жыл|ғасыр|орын|бөлім|маусым|қабат|күн|сынып)',text[m.end():]) else integer_words(m[1]),text)
    text=re.sub(r'(?<!\w)[+−-]?\d+(?:[.,]\d+)?\s*%',lambda m:decimal_words(m[0].rstrip('%').strip())+' пайыз',text)
    text=re.sub(r'(?<!\w)[+−-]?\d+[.,]\d+(?!\d)',lambda m:decimal_words(m[0]),text)
    text=re.sub(r'(?<![\w\d])[+−-]\d+',lambda m:decimal_words(m[0]),text)
    text=re.sub(r'\d+',lambda m:integer_words(m[0]),text)
    return text
