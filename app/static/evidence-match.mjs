// Exact normalized matching only; never guess OCR coordinates.
export function normalizeEvidence(value) {
 return value.normalize('NFKC').replace(/[يى]/g,'ی').replace(/ك/g,'ک')
  .replace(/[\s\u200c\u200d\u200e\u200f\u202a-\u202e]+/g,'');
}
export function matchingItems(items, evidence) {
 const needle=normalizeEvidence(evidence);
 if (needle.length<8) return [];
 let text='', spans=[];
 items.forEach((item,index)=>{
  const value=normalizeEvidence(item.str || '');
  spans.push({index,start:text.length,end:text.length+value.length});
  text+=value;
 });
 const start=text.indexOf(needle);
 // Ambiguous repeated passages must not select an arbitrary occurrence.
 if(start<0 || text.indexOf(needle,start+1)>=0) return [];
 const end=start+needle.length;
 return spans.filter(s=>s.end>s.start && s.start>=start && s.end<=end).map(s=>s.index);
}
