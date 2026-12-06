import React from 'react';
import {render,screen,waitFor} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {beforeEach,afterEach,describe,it,expect,vi} from 'vitest';
import {VoiceAnswer} from './VoiceAnswer';
import {BrowserTTS,SilentTTS} from './tts';
import {preparePreview} from './recordingAudio';
vi.mock('./recordingAudio',async original=>({...await original<typeof import('./recordingAudio')>(),preparePreview:vi.fn(),monitorInput:vi.fn(()=>Object.assign(vi.fn(),{resume:vi.fn().mockResolvedValue(undefined)}))}));

const question={id:'question-1',text:'Why did you choose a baseline, and what evidence supports it?',competency:'method'};
let trackStop:ReturnType<typeof vi.fn>,getMedia:ReturnType<typeof vi.fn>,cancel:ReturnType<typeof vi.fn>,speak:ReturnType<typeof vi.fn>;
class FakeUtterance{onstart:any;onend:any;onerror:any;lang='';rate=1;voice:any;constructor(public text:string){}}
class FakeRecorder{
 static isTypeSupported(){return true}
 state='inactive';mimeType='audio/webm';ondataavailable:any;onstop:any;onerror:any;
 start(){this.state='recording'}
 stop(){this.state='inactive';this.ondataavailable?.({data:new Blob(['synthetic-audio'],{type:'audio/webm'})});this.onstop?.()}
}
beforeEach(()=>{
 vi.mocked(preparePreview).mockResolvedValue({wav:new Blob(['preview'],{type:'audio/wav'}),signal:{peak:.4,rms:.1,silent:false,duration:1}});
 vi.spyOn(HTMLMediaElement.prototype,'pause').mockImplementation(()=>{});
 vi.spyOn(HTMLMediaElement.prototype,'play').mockResolvedValue(undefined);
 const preferences=new Map<string,string>();
 Object.defineProperty(window,'localStorage',{value:{getItem:(key:string)=>preferences.get(key)??null,setItem:(key:string,value:string)=>preferences.set(key,value),clear:()=>preferences.clear()},configurable:true});
 trackStop=vi.fn();getMedia=vi.fn().mockResolvedValue({getTracks:()=>[{stop:trackStop}]});
 Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:getMedia},configurable:true});
 vi.stubGlobal('MediaRecorder',FakeRecorder);vi.stubGlobal('SpeechSynthesisUtterance',FakeUtterance);
 cancel=vi.fn();speak=vi.fn((u:FakeUtterance)=>{u.onstart?.();u.onend?.()});
 Object.defineProperty(window,'speechSynthesis',{value:{speak,cancel,getVoices:()=>[]},configurable:true});
 URL.createObjectURL=vi.fn().mockReturnValue('blob:synthetic');URL.revokeObjectURL=vi.fn();
});
afterEach(()=>{vi.unstubAllGlobals();vi.restoreAllMocks()});

describe('voice input and exact question playback',()=>{
 it('speaks the exact question but never opens the microphone on mount',()=>{
  render(<VoiceAnswer sid="session-one" question={question} onComplete={vi.fn()}/>);
  expect(speak).toHaveBeenCalled();expect(speak.mock.calls[0][0].text).toBe(question.text);expect(getMedia).not.toHaveBeenCalled();
  expect(screen.queryByRole('textbox')).toBeNull();
 });
 it('records only after user action, stops tracks, reviews and submits audio before processing',async()=>{
  const calls:string[]=[];vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{calls.push(url);if(url.endsWith('/audio')){expect(init.body instanceof FormData).toBe(true);return new Response(JSON.stringify({id:'turn-one'}))}return new Response('{}')}));
  const done=vi.fn().mockResolvedValue(undefined);render(<VoiceAnswer sid="s-one" question={question} onComplete={done}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Start Recording/}));
  await user.click(await screen.findByRole('button',{name:/Stop Recording/}));
  expect(trackStop).toHaveBeenCalled();expect(cancel).toHaveBeenCalled();
  expect(await screen.findByLabelText('Review recorded answer')).toBeTruthy();
  await user.click(screen.getByRole('button',{name:/Submit Audio Answer/}));
  await waitFor(()=>expect(done).toHaveBeenCalled());
  expect(calls).toEqual(['/api/voice/sessions/s-one/audio','/api/voice/turns/turn-one/process']);
 });
 it('supports retaking before submission',async()=>{
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Start Recording/}));await user.click(await screen.findByRole('button',{name:/Stop Recording/}));
  await user.click(await screen.findByRole('button',{name:'Retake'}));expect(screen.queryByLabelText('Review recorded answer')).toBeNull();
  expect((screen.getByRole('button',{name:/Start Recording/}) as HTMLButtonElement).disabled).toBe(false);
 });
 it('explains microphone denial without claiming to record',async()=>{
  getMedia.mockRejectedValue(new DOMException('denied','NotAllowedError'));
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);
  await userEvent.click(screen.getByRole('button',{name:/Start Recording/}));
  expect((await screen.findByRole('alert')).textContent).toContain('permission was denied');expect(screen.queryByRole('button',{name:/Stop Recording/})).toBeNull();
 });
 it('handles a missing microphone and unsupported browser',async()=>{
  getMedia.mockRejectedValue(new DOMException('missing','NotFoundError'));
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);
  await userEvent.click(screen.getByRole('button',{name:/Start Recording/}));expect((await screen.findByRole('alert')).textContent).toContain('No microphone');
  Object.defineProperty(navigator,'mediaDevices',{value:undefined,configurable:true});
  await userEvent.click(screen.getByRole('button',{name:/Start Recording/}));expect(screen.getByRole('alert').textContent).toContain('does not support');
 });
 it('replays and mutes question playback',async()=>{
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Replay Question/}));expect(speak.mock.calls.length).toBe(2);
  await user.click(screen.getByRole('button',{name:'Mute question'}));expect(screen.getByRole('button',{name:'Unmute question'})).toBeTruthy();expect(cancel).toHaveBeenCalled();
 });
 it('provides a readable fallback for unavailable speech',()=>{
  const state=vi.fn();new SilentTTS().speak(question.text,state);expect(state).toHaveBeenCalledWith(expect.stringContaining('Read the displayed question'));
  Object.defineProperty(window,'speechSynthesis',{value:undefined,configurable:true});
  expect(new BrowserTTS().available).toBe(false);
  new BrowserTTS().speak(question.text,state);expect(state).toHaveBeenCalledWith(expect.stringContaining('Speech unavailable'));
 });
 it('blocks silent drafts and tells the student to retake',async()=>{
  vi.mocked(preparePreview).mockResolvedValue({wav:new Blob(['silent'],{type:'audio/wav'}),signal:{peak:0,rms:0,silent:true,duration:2}});
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Start Recording/}));await user.click(await screen.findByRole('button',{name:/Stop Recording/}));
  expect((await screen.findByRole('alert')).textContent).toContain('No microphone signal');
  expect((screen.getByRole('button',{name:/Submit Audio Answer/}) as HTMLButtonElement).disabled).toBe(true);
 });
 it('offers explicit playback of the prepared WAV preview',async()=>{
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:/Start Recording/}));await user.click(await screen.findByRole('button',{name:/Stop Recording/}));
  await user.click(await screen.findByRole('button',{name:/Play my recording/}));expect(HTMLMediaElement.prototype.play).toHaveBeenCalled();expect(screen.getByRole('link',{name:'Download recording'})).toBeTruthy();
 });
 it('allows a failed answer retake and marks the replacement explicitly',async()=>{
  const saved:any={id:'failed-turn',question_id:question.id,status:'transcription_failed',can_replace_audio:true,audio_diagnostics:{digital_silence:true}};
  const calls:any[]=[];vi.stubGlobal('fetch',vi.fn(async(url:string,init:RequestInit)=>{calls.push([url,init]);return new Response(JSON.stringify(url.endsWith('/audio')?{id:'failed-turn'}:{}))}));
  render(<VoiceAnswer sid="s" question={question} savedTurn={saved} onComplete={vi.fn().mockResolvedValue(undefined)}/>);const user=userEvent.setup();
  await user.click(screen.getByRole('button',{name:'Retake failed answer'}));await user.click(screen.getByRole('button',{name:/Start Recording/}));await user.click(await screen.findByRole('button',{name:/Stop Recording/}));
  await user.click(await screen.findByRole('button',{name:/Submit Audio Answer/}));await waitFor(()=>expect(calls.length).toBe(2));
  expect((calls[0][1].body as FormData).get('replace_failed')).toBe('true');
 });
 it('records from the selected microphone',async()=>{
  Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:getMedia,enumerateDevices:vi.fn().mockResolvedValue([{kind:'audioinput',deviceId:'usb-mic',label:'USB microphone'}])},configurable:true});
  render(<VoiceAnswer sid="s" question={question} onComplete={vi.fn()}/>);const user=userEvent.setup();
  await screen.findByRole('option',{name:'USB microphone'});await user.selectOptions(screen.getByRole('combobox',{name:'Microphone'}),'usb-mic');
  await user.click(screen.getByRole('button',{name:/Start Recording/}));await screen.findByRole('button',{name:/Stop Recording/});
  expect(getMedia.mock.calls[0][0].audio.deviceId).toEqual({exact:'usb-mic'});
  await user.click(screen.getByRole('button',{name:/Stop Recording/}));
 });
});
