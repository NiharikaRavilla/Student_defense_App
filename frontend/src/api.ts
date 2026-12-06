export async function api<T=any>(path:string,init:RequestInit={}):Promise<T>{
 const headers=new Headers(init.headers);headers.set('X-Requested-With','defense-studio');
 if(init.body&&!(init.body instanceof FormData))headers.set('Content-Type','application/json');
 const res=await fetch('/api'+path,{...init,headers,credentials:'same-origin'});
 if(!res.ok){let message='Operation failed. Please retry.';try{const body=await res.json();message=typeof body.detail==='string'?body.detail:'Check your input and try again.'}catch{}throw new Error(message)}
 return res.json();
}
export type Question={id:string;text:string;competency:string};
export type Session={id:string;artifact_id?:string|null;report_name?:string|null;status:string;project_id:string;provider:string;answered?:number;question_limit:number;current_question:Question|null;history?:any[];remaining_seconds?:number|null;can_resume?:boolean;review_required?:boolean;review_notice?:string;generation_audit?:any[]};
export type Turn={id:string;session_id:string;question_id:string;question:string;status:string;duration:number;mime_type:string;transcript:string;stt_provider:string;stt_model:string;error_code:string;review_flags:any[];result?:any;question_context?:any;audio_diagnostics?:{digital_silence?:boolean;peak?:number;speech_detected?:boolean};can_replace_audio?:boolean;prior_recording_count?:number};
