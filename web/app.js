const $=id=>document.getElementById(id), show=(id,text)=>$(id).textContent=text;
let config,token,current='play';
async function call(body){
 const r=await fetch(config.Api,{method:'POST',headers:{Authorization:token,'Content-Type':'application/json'},body:JSON.stringify(body)});
 const x=await r.json();
 if(!x.release)throw Error(x.message||'Check API logs');
 return {...x,http:r.status};
}
async function refresh(){
 try{
 const x=await call({action:'history'});
 show('team',x.team.toUpperCase()+'   /   AMAZON BEDROCK');
 show('ver',x.release);
 const r=x.rows.filter(v=>v.team);
 show('total',r.length);show('masked',r.filter(v=>v.status==='Masked').length);
 show('denied',r.filter(v=>v.status==='Blocked'||v.status==='Model denied').length);
 const dep=current==='dep';
 show('heading',dep?'Pipeline activity · newest first':'Gateway decisions · metadata only');
 $('rows').replaceChildren();
 function line(values,tag='td'){const tr=$('rows').insertRow();values.forEach(v=>{const cell=document.createElement(tag);cell.textContent=v;tr.append(cell)})}
 line(dep?['UTC','Release','Stage','Evidence']:['UTC','Team','Release','Decision','Tokens','Gateway time'],'th');
 for(const row of (dep?x.rows.filter(v=>v.stage):r)){
 const time=new Date(Number(row.pk.split('-')[0])/1e6).toISOString().slice(11,19);
 line(dep?[time,row.release,row.stage,row.detail]:[time,row.team,row.release,row.status,row.tokens,row.ms+' ms']);
 }
 }catch(e){show('err',e.message)}
}
$('auth').onsubmit=async e=>{
 e.preventDefault();
 try{
 config=await (await fetch('/config.json')).json();
 const a=await fetch('https://cognito-idp.us-east-1.amazonaws.com/',{method:'POST',headers:{'Content-Type':'application/x-amz-json-1.1','X-Amz-Target':'AWSCognitoIdentityProviderService.InitiateAuth'},body:JSON.stringify({AuthFlow:'USER_PASSWORD_AUTH',ClientId:config.Client,AuthParameters:{USERNAME:$('user').value,PASSWORD:$('pass').value}})});
 $('pass').value='';
 if(!a.ok)throw Error('Check your lab credentials.');
 token=(await a.json()).AuthenticationResult.IdToken;
 $('login').hidden=true;$('desk').hidden=$('out').hidden=false;show('err','');await refresh();
 }catch(e){show('err',e.message)}
};
$('out').onclick=()=>location.reload();
$('pii').onclick=()=>$('text').value='Summarize this ticket. Email sam@example.com or call +1 202-555-0143 about a duplicate $42 charge.';
$('word').onclick=()=>$('text').value='Summarize the ORCHID-PRIVATE memo.';
$('refresh').onclick=refresh;
for(const id of ['play','gov','dep'])$(id).onclick=()=>{
 current=id;document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.id===id));
 $('panels').hidden=id!=='play';$('history').hidden=id==='play';refresh();
};
$('send').onclick=async()=>{
 $('send').disabled=true;
 show('status','Checking policy…');show('clean','—');show('reply','—');show('meta','');
 try{
 const x=await call({model:$('model').value,text:$('text').value});
 show('status','HTTP '+x.http+'  ·  '+x.status);
 show('clean',x.filtered||'Request stopped before inference.');
 show('reply',x.answer||'No model response.');
 show('meta',x.release+'   /   '+x.tokens+' tokens   /   '+x.ms+' ms   /   '+x.pk.slice(-6));
 await refresh();
 }catch(e){show('status',e.message)}
 finally{$('send').disabled=false}
};
