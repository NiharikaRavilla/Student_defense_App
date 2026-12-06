import React from 'react';
import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {afterEach,expect,it,vi} from 'vitest';
import {App} from './main';

vi.mock('./VoiceAnswer',()=>({VoiceAnswer:()=> <div>Voice answer controls</div>}));
afterEach(()=>{window.history.replaceState(null,'','/');vi.unstubAllGlobals();vi.restoreAllMocks()});

function setup(resumable=false){
 window.history.replaceState(null,'','/');
 const project={id:'project',title:'My project',rubric:[],artifacts:[{id:'old-report',filename:'old-ctab.pdf'}]};
 const session={id:'session',project_id:'project',status:'active',can_resume:true,answered:2,question_limit:6,provider:'Test',report_name:'new-report.pdf',current_question:{id:'q3',text:'Explain the next decision?',competency:'method'}};
 const fetcher=vi.fn(async(url:string,init?:RequestInit)=>{
  let value:any={};
  if(url==='/api/auth/me')value={id:'student',role:'student',name:'Student'};
  else if(url==='/api/projects')value=[project];
  else if(url==='/api/projects/project')value=project;
  else if(url==='/api/interviews')value=resumable?[{id:'session',project_title:'My project',status:'incomplete',can_resume:true,turns:2,question_limit:6}]:[];
  else if(url==='/api/projects/project/artifacts'){expect(init?.body).toBeInstanceOf(FormData);value={id:'new-report'}}
  else if(url==='/api/projects/project/interviews?artifact_id=new-report'||url==='/api/interviews/session'||url==='/api/interviews/session/resume')value=session;
  else if(url.endsWith('/turns'))value=[];
  return new Response(JSON.stringify(value));
 });
 vi.stubGlobal('fetch',fetcher);return fetcher;
}
async function consent(){const user=userEvent.setup();await user.click(await screen.findByRole('checkbox'));await user.click(screen.getByRole('button',{name:'Continue to my defense'}));return user}

it('starts only with the freshly chosen report and hides older upload names',async()=>{
 const fetcher=setup();render(<App/>);const user=await consent();
 await user.click(screen.getByRole('button',{name:/Open project/}));
 const begin=screen.getByRole('button',{name:/Begin \/ resume/}) as HTMLButtonElement;expect(begin.disabled).toBe(true);
 expect(screen.queryByText('old-ctab.pdf')).toBeNull();
 await user.upload(screen.getByLabelText('Upload project report'),new File(['synthetic report'],'new-report.pdf',{type:'application/pdf'}));
 await waitFor(()=>expect(begin.disabled).toBe(false));
 expect(screen.getByText('new-report.pdf')).toBeTruthy();
 await user.click(begin);
 await screen.findByText('Voice answer controls');
 expect(fetcher.mock.calls.some(([url])=>url==='/api/projects/project/interviews?artifact_id=new-report')).toBe(true);
 expect(screen.queryByText('old-ctab.pdf')).toBeNull();
});

it('shows Resume for an unfinished assessment and warns on closing the active page',async()=>{
 const fetcher=setup(true);const view=render(<App/>);const user=await consent();
 const resume=screen.getByRole('button',{name:/Resume/});
 expect(resume.textContent).toContain('2 / 6 answers');
 await user.click(resume);await screen.findByText('Voice answer controls');
 expect(fetcher.mock.calls.some(([url,init])=>url==='/api/interviews/session/resume'&&init?.method==='POST')).toBe(true);
 expect(screen.queryByText('Defense complete.')).toBeNull();
 const event=new Event('beforeunload',{cancelable:true});window.dispatchEvent(event);expect(event.defaultPrevented).toBe(true);
 view.unmount();const later=new Event('beforeunload',{cancelable:true});window.dispatchEvent(later);expect(later.defaultPrevented).toBe(false);
});
