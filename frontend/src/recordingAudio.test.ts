import {describe,it,expect} from 'vitest';
import {pcmWav,signalOf,captureOptions} from './recordingAudio';
describe('finite PCM previews and signal detection',()=>{
 it('detects exact silence instead of accepting a recording timer as speech',()=>{
  expect(signalOf(new Float32Array(16000),16000)).toEqual({peak:0,rms:0,silent:true,duration:1});
  expect(signalOf(new Float32Array([0,.5,-.5]),16000).silent).toBe(false);
 });
 it('encodes a WAV with a finite sample count and correct content type',()=>{
  const wav=pcmWav(new Float32Array(32000),16000);expect(wav.type).toBe('audio/wav');expect(wav.size).toBe(44+64000);
 });
 it('turns processing off for troubleshooting while preserving exact device selection',()=>{
  expect(captureOptions('usb')).toEqual({audio:{deviceId:{exact:'usb'},echoCancellation:false,noiseSuppression:false,autoGainControl:false},video:false});
  expect((captureOptions('',true).audio as MediaTrackConstraints).noiseSuppression).toBe(true);
 });
});
