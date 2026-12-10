/* Find top-level main definitions while ignoring comments and literals. */
(function(root){
 'use strict';
 function mask(source){
  const out=source.split('');let i=0;
  const blank=(a,b)=>{for(let k=a;k<b;k++)if(out[k]!=='\n'&&out[k]!=='\r')out[k]=' ';};
  while(i<source.length){
   const start=i;
   if(source.startsWith('//',i)){while(i<source.length&&source[i]!=='\n')i++;blank(start,i);}
   else if(source.startsWith('/*',i)){const end=source.indexOf('*/',i+2);i=end<0?source.length:end+2;blank(start,i);}
   else if(source.startsWith('R"',i)){const open=source.indexOf('(',i+2);if(open<0||open-i>18){i++;continue;}const end=source.indexOf(')'+source.slice(i+2,open)+'"',open+1);i=end<0?source.length:end+source.slice(i+2,open).length+2;blank(start,i);}
   else if(source[i]==='"'||source[i]==="'"){const quote=source[i++];while(i<source.length){if(source[i]==='\\'){i+=2;continue;}if(source[i++]===quote)break;}blank(start,i);}
   else i++;
  }
  return out.join('').replace(/^[ \t]*#.*(?:\\\r?\n.*)*/gm,line=>line.replace(/[^\r\n]/g,' '));
 }
 function definitions(source){
  const clean=mask(source),tokens=[...clean.matchAll(/[A-Za-z_]\w*|[^\s]/g)].map(m=>({value:m[0],start:m.index,end:m.index+m[0].length}));
  let depth=0,boundary=0;const result=[];
  for(let i=0;i<tokens.length;i++){
   const token=tokens[i];
   if(depth===0&&token.value==='main'&&tokens[i+1]?.value==='('){
    let j=i+1,parens=0;for(;j<tokens.length;j++){if(tokens[j].value==='(')parens++;if(tokens[j].value===')'&&--parens===0)break;}
    // A prototype or function call is not a main definition.
    if(tokens[j+1]?.value!=='{')continue;
    let k=j+1,braces=0;for(;k<tokens.length;k++){if(tokens[k].value==='{')braces++;if(tokens[k].value==='}'&&--braces===0)break;}
    if(k===tokens.length)throw Error('Unclosed main() body.');
    const start=tokens[boundary]?.start??token.start;
    result.push({start,end:tokens[k].end,line:source.slice(0,token.start).split('\n').length});
    i=k;boundary=k+1;continue;
   }
   if(token.value==='{')depth++;
   if(token.value==='}')depth--;
   if(depth===0&&(token.value===';'||token.value==='}'))boundary=i+1;
  }
  return result;
 }
 function select(source,index){
  const mains=definitions(source);if(!Number.isInteger(index)||index<0||index>=mains.length)throw Error('Invalid program index.');
  // Explicit lab separators indicate standalone examples with their own globals,
  // headers and trailing helpers. Use them only when every section has one main.
  const cuts=[0,...[...source.matchAll(/^[ \t]*\/\/[ \t]*={5,}[^\r\n]*$/gm)].map(match=>match.index),source.length];
  const sections=[];
  for(let i=0;i<cuts.length-1;i++){
   const contained=mains.filter(main=>main.start>=cuts[i]&&main.end<=cuts[i+1]);
   if(contained.length)sections.push({start:cuts[i],end:cuts[i+1],mains:contained});
  }
  if(sections.length===mains.length&&sections.every(section=>section.mains.length===1)){
   const section=sections.find(section=>section.mains[0]===mains[index]);
   if(section)return source.slice(0,section.start).replace(/[^\r\n]/g,' ')+source.slice(section.start,section.end)+source.slice(section.end).replace(/[^\r\n]/g,' ');
  }
  let text=source;for(let i=mains.length-1;i>=0;i--)if(i!==index){const main=mains[i];text=text.slice(0,main.start)+text.slice(main.start,main.end).replace(/[^\r\n]/g,' ')+text.slice(main.end);}
  return text;
 }
 const api={definitions,select};root.NativePrograms=api;if(typeof module!=='undefined')module.exports=api;
})(typeof self==='undefined'?globalThis:self);
