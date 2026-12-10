const assert=require('node:assert/strict');
const {definitions,select}=require('../online-oracle-compiler/native-programs.js');
const code=`#include <stdio.h>
// main() { ignored }
const char *s="int main() { ignored }";
int helper(void){return 1;}
int main(void){if(1){puts("one");}return 0;}
/* int main(){ignored} */
int main(void){puts("two");return helper();}`;
assert.equal(definitions(code).length,2);
for(let i=0;i<2;i++){
 const chosen=select(code,i);assert.equal(definitions(chosen).length,1);assert.equal(chosen.split('\n').length,code.split('\n').length);
 assert.ok(chosen.includes('int helper(void)'));
}
assert.equal(definitions('int main(void);').length,0);
assert.equal(definitions('void f(){const char*s=R"abc(int main(){})abc";} int main(){return 0;}').length,1);
assert.throws(()=>select(code,2),/Invalid program/);
console.log('PASS program definition discovery, comments/literals, shared helpers, source lines and invalid selection');

const separated='#include <stdio.h>\nint main(){return 0;}\n// ==========\n#include <conio.h>\nint main(){getch();return 0;}';
assert.equal(definitions(separated).length,2);
assert.ok(!select(separated,0).includes('conio.h'));
assert.ok(select(separated,1).includes('conio.h'));
assert.equal(definitions(select(separated,0)).length,1);
console.log('PASS explicit lab sections isolate unrelated headers and definitions');
