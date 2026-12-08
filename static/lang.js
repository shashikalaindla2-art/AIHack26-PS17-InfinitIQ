const L={en:'English',te:'తెలుగు (Telugu)',hi:'हिन्दी (Hindi)',ta:'தமிழ் (Tamil)',kn:'ಕನ್ನಡ (Kannada)',ml:'മലയാളം (Malayalam)',mr:'मराठी (Marathi)',bn:'বাংলা (Bengali)',gu:'ગુજરાતી (Gujarati)',pa:'ਪੰਜਾਬੀ (Punjabi)',or:'ଓଡ଼ିଆ (Odia)',as:'অসমীয়া (Assamese)',ur:'اردو (Urdu)',ne:'नेपाली (Nepali)',sa:'संस्कृतम् (Sanskrit)',es:'Español',fr:'Français',ar:'العربية',zh:'中文',ja:'日本語',de:'Deutsch',ru:'Русский'};
const sel=document.getElementById('langsel');sel.innerHTML=Object.entries(L).map(([k,v])=>`<option value="${k}">${v}</option>`).join('');
const m=document.cookie.match(/googtrans=\/en\/(\w+)/);sel.value=m?m[1]:'en';
sel.onchange=()=>{const v=sel.value,h=location.hostname;
 if(v==='en'){document.cookie='googtrans=;expires=Thu, 01 Jan 1970 00:00:00 UTC;path=/';document.cookie='googtrans=;expires=Thu, 01 Jan 1970 00:00:00 UTC;path=/;domain='+h}
 else document.cookie='googtrans=/en/'+v+';path=/';location.reload()};
function gtInit(){new google.translate.TranslateElement({pageLanguage:'en',autoDisplay:false},'google_translate_element')}
const th=document.getElementById('theme'),ap=t=>{document.documentElement.dataset.theme=t;th.innerHTML='<i class="bi bi-'+(t==='dark'?'sun':'moon-stars')+'"></i>'};
ap(localStorage.getItem('theme')||'light');th.onclick=()=>{const t=document.documentElement.dataset.theme==='dark'?'light':'dark';localStorage.setItem('theme',t);ap(t)};
