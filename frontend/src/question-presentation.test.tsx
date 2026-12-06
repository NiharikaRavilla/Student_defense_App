import React from 'react';
import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {describe,it,beforeEach,afterEach,expect,vi} from 'vitest';
import {App} from './main';

const approved='How does Contrastive Token Editing reduce social bias in language models?';
let spoken:ReturnType<typeof vi.fn>;
class Utterance{onstart:any;onend:any;onerror:any;lang='';rate=1;voice:any;constructor(public text:string){}}
beforeEach(()=>{
 window.history.replaceState(null,'','/?session=quality-session');
 Object.defineProperty(window,'localStorage',{value:{getItem:()=>null,setItem:()=>{}},configurable:true});
 spoken=vi.fn((u:Utterance)=>{u.onstart?.();u.onend?.()});
 Object.defineProperty(window,'speechSynthesis',{value:{speak:spoken,cancel:vi.fn(),getVoices:()=>[]},configurable:true});
 vi.stubGlobal('SpeechSynthesisUtterance',Utterance);
});
afterEach(()=>{window.history.replaceState(null,'','/');vi.unstubAllGlobals();vi.restoreAllMocks()});
function mockApi(review=false){
 vi.stubGlobal('fetch',vi.fn(async(url:string)=>{
  let value:any={};
  if(url==='/api/auth/me')value={id:'student',name:'Student',role:'student'};
  else if(url==='/api/projects'||url==='/api/interviews'||url.endsWith('/turns'))value=[];
  else if(url==='/api/voice/config')value={stt:'whisper',tts:'browser',retention_days:30};
  else if(url==='/api/interviews/quality-session')value={id:'quality-session',project_id:'project',status:review?'faculty_review':'active',provider:'Test adapter',answered:0,question_limit:6,current_question:review?null:{id:'question',text:approved,competency:'method',source_ids:['source-secret']},review_notice:'Your saved work is available for faculty review.',generation_audit:[{candidate:'INTERNAL REJECTED CANDIDATE'}]};
  else if(url==='/api/voice/consent')value={accepted:true};
  return new Response(JSON.stringify(value));
 }));
}
async function consent(){const user=userEvent.setup();await user.click(await screen.findByRole('checkbox'));await user.click(screen.getByRole('button',{name:'Continue to my defense'}))}
describe('approved question presentation boundary',()=>{
 it('displays and speaks exactly the same approved question without source metadata',async()=>{
  mockApi();render(<App/>);await consent();
  const heading=await screen.findByRole('heading',{name:approved});
  await waitFor(()=>expect(spoken).toHaveBeenCalled());expect(spoken.mock.calls[0][0].text).toBe(heading.textContent);
  expect(screen.queryByText('source-secret')).toBeNull();expect(screen.queryByText('INTERNAL REJECTED CANDIDATE')).toBeNull();
 });
 it('does not display or speak a rejected candidate when faculty review is required',async()=>{
  mockApi(true);render(<App/>);await consent();
  expect(await screen.findByRole('heading',{name:'Faculty review needed'})).toBeTruthy();
  expect(spoken).not.toHaveBeenCalled();expect(screen.queryByRole('button',{name:/Start Recording/})).toBeNull();expect(screen.queryByText('INTERNAL REJECTED CANDIDATE')).toBeNull();
 });
});
