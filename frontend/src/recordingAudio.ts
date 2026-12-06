export type Signal={peak:number;rms:number;silent:boolean;duration:number};
export function signalOf(samples:Float32Array,sampleRate:number):Signal{
 let peak=0,sum=0;for(const value of samples){peak=Math.max(peak,Math.abs(value));sum+=value*value}
 return {peak,rms:Math.sqrt(sum/Math.max(1,samples.length)),silent:peak<=1e-7,duration:samples.length/sampleRate};
}
export function pcmWav(samples:Float32Array,rate:number):Blob{
 const data=new ArrayBuffer(44+samples.length*2),v=new DataView(data);
 const write=(at:number,s:string)=>{for(let i=0;i<s.length;i++)v.setUint8(at+i,s.charCodeAt(i))};
 write(0,'RIFF');v.setUint32(4,36+samples.length*2,true);write(8,'WAVE');write(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,rate,true);v.setUint32(28,rate*2,true);v.setUint16(32,2,true);v.setUint16(34,16,true);write(36,'data');v.setUint32(40,samples.length*2,true);
 samples.forEach((sample,i)=>{const value=Math.max(-1,Math.min(1,sample));v.setInt16(44+i*2,value<0?value*32768:value*32767,true)});
 return new Blob([data],{type:'audio/wav'});
}
export async function preparePreview(blob:Blob):Promise<{wav:Blob;signal:Signal}>{
 const ctx=new AudioContext();
 try{
  const audio=await ctx.decodeAudioData(await blob.arrayBuffer()),mono=new Float32Array(audio.length);
  for(let channel=0;channel<audio.numberOfChannels;channel++){
   const values=audio.getChannelData(channel);for(let i=0;i<values.length;i++)mono[i]+=values[i]/audio.numberOfChannels;
  }
  const rate=16000,resampled=new Float32Array(Math.floor(mono.length*rate/audio.sampleRate));
  for(let i=0;i<resampled.length;i++){
   const position=i*audio.sampleRate/rate,left=Math.floor(position),fraction=position-left;
   resampled[i]=mono[left]*(1-fraction)+(mono[Math.min(left+1,mono.length-1)]??0)*fraction;
  }
  return {wav:pcmWav(resampled,rate),signal:signalOf(resampled,rate)};
 }finally{await ctx.close()}
}
export type MeterState='running'|'suspended'|'unavailable'|'closed';
export type InputMonitor=(()=>void)&{resume:()=>Promise<void>};
export function captureOptions(device:string,processing=false):MediaStreamConstraints{
 return {audio:{echoCancellation:processing,noiseSuppression:processing,autoGainControl:processing,...(device?{deviceId:{exact:device}}:{})},video:false};
}
export function monitorInput(stream:MediaStream,onLevel:(level:number)=>void,onState:(s:MeterState)=>void=()=>{}):InputMonitor{
 if(typeof AudioContext==='undefined'){onState('unavailable');return Object.assign(()=>{},{resume:async()=>{}})}
 const ctx=new AudioContext(),source=ctx.createMediaStreamSource(stream),analyser=ctx.createAnalyser();
 const status=()=>onState(ctx.state==='running'?'running':ctx.state==='closed'?'closed':'suspended');
 ctx.onstatechange=status;status();
 analyser.fftSize=2048;source.connect(analyser);
 const buffer=new Float32Array(analyser.fftSize);let frame=0;
 const tick=()=>{if(ctx.state==='running'){analyser.getFloatTimeDomainData(buffer);onLevel(signalOf(buffer,ctx.sampleRate).peak)}frame=requestAnimationFrame(tick)};
 const stop=Object.assign(()=>{cancelAnimationFrame(frame);ctx.onstatechange=null;source.disconnect();analyser.disconnect();void ctx.close().catch(()=>{})},{resume:async()=>{try{await ctx.resume()}finally{status()}}});
 void stop.resume().catch(()=>{});tick();return stop;
}
