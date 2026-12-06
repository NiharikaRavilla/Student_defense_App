import React from 'react';
import {render,screen} from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import {it,expect,vi,afterEach} from 'vitest';
import {MicrophoneCheck} from './MicrophoneCheck';
import {monitorInput} from './recordingAudio';
vi.mock('./recordingAudio',async original=>({...await original<typeof import('./recordingAudio')>(),monitorInput:vi.fn()}));
afterEach(()=>{vi.restoreAllMocks();vi.unstubAllGlobals()});
it('opens the microphone only on request and stops it without recording or uploading',async()=>{
 const stop=vi.fn(),meterStop=vi.fn();const gum=vi.fn().mockResolvedValue({getTracks:()=>[{stop}],getAudioTracks:()=>[{label:'USB mic',readyState:'live',muted:false}]});
 Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:gum},configurable:true});
 vi.mocked(monitorInput).mockImplementation((_s,level,status)=>{level(.3);status?.('running');return Object.assign(meterStop,{resume:async()=>{}})});
 const fetcher=vi.fn();vi.stubGlobal('fetch',fetcher);const active=vi.fn();
 render(<MicrophoneCheck device="usb" processing={false} disabled={false} onActive={active}/>);
 expect(gum).not.toHaveBeenCalled();await userEvent.click(screen.getByRole('button',{name:'Start microphone check'}));
 expect(await screen.findByText('Input signal detected. Stop the check, then record your answer.')).toBeTruthy();
 expect(gum.mock.calls[0][0].audio.deviceId).toEqual({exact:'usb'});expect(fetcher).not.toHaveBeenCalled();
 await userEvent.click(screen.getByRole('button',{name:'Stop microphone check'}));expect(stop).toHaveBeenCalled();expect(meterStop).toHaveBeenCalled();
});
it('explains a suspended meter without falsely claiming the microphone is silent',async()=>{
 Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:vi.fn().mockResolvedValue({getTracks:()=>[{stop:vi.fn()}],getAudioTracks:()=>[]})},configurable:true});
 const resume=vi.fn().mockResolvedValue(undefined);
 vi.mocked(monitorInput).mockImplementation((_s,_level,status)=>{status?.('suspended');return Object.assign(vi.fn(),{resume})});
 render(<MicrophoneCheck device="" processing={false} disabled={false} onActive={vi.fn()}/>);
 await userEvent.click(screen.getByRole('button',{name:'Start microphone check'}));
 expect(await screen.findByText('The browser paused the input meter. Select Enable input meter below.')).toBeTruthy();
 await userEvent.click(screen.getByRole('button',{name:'Enable input meter'}));expect(resume).toHaveBeenCalled();
});
