import { mkdir, writeFile } from 'node:fs/promises';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const output = resolve(root, 'docs/readme');

const hero = String.raw`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1600 500" role="img" aria-labelledby="title desc">
<title id="title">BolDukaan: Hisaab, by voice</title>
<desc id="desc">A voice-first kirana counter. One close sentence becomes reviewed rows and a dated estimate.</desc>
<defs>
  <linearGradient id="paper" x2="1" y2="1"><stop stop-color="#fffdf7"/><stop offset="1" stop-color="#edf5f1"/></linearGradient>
  <linearGradient id="orb" x2="0" y2="1"><stop stop-color="#0c6156"/><stop offset="1" stop-color="#063f39"/></linearGradient>
  <filter id="shadow" x="-20%" y="-20%" width="140%" height="150%"><feDropShadow dx="0" dy="18" stdDeviation="18" flood-color="#0b3f38" flood-opacity=".12"/></filter>
</defs>
<rect width="1600" height="500" rx="34" fill="url(#paper)"/>
<circle cx="1480" cy="25" r="205" fill="#dceee7" opacity=".68"/>
<circle cx="1365" cy="455" r="188" fill="#f6e9c8" opacity=".48"/>
<g font-family="Inter,Segoe UI,Arial,sans-serif" fill="#10211e">
  <rect x="68" y="60" width="54" height="54" rx="17" fill="#064e45"/>
  <path d="M87 84v8m8-18v28m8-20v12m8-7v3" stroke="#fff" stroke-width="4" stroke-linecap="round"/>
  <text x="140" y="99" font-size="30" font-weight="750">BolDukaan</text>
  <text x="68" y="205" font-size="64" font-weight="760" letter-spacing="-2">Roz ka hisaab.</text>
  <text x="68" y="277" font-size="64" font-weight="760" letter-spacing="-2" fill="#07564c">Bol ke. Check karke.</text>
  <text x="70" y="330" font-size="25" fill="#52615d">Ek close sentence. Saaf rows. Haan se save.</text>
  <rect x="68" y="374" width="505" height="67" rx="20" fill="#fff" stroke="#d3e0da"/>
  <circle cx="101" cy="407" r="7" fill="#6536dc"/>
  <text x="123" y="416" font-size="21" font-weight="650">No API key  ?  Local parser  ?  Integer paise</text>
</g>
<g filter="url(#shadow)">
  <rect x="770" y="67" width="750" height="365" rx="30" fill="#fff" stroke="#d4e1dc" stroke-width="2"/>
  <rect x="795" y="91" width="700" height="85" rx="22" fill="#f1ebff"/>
  <text x="823" y="123" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="14" font-weight="700" fill="#5934b9">BOLIYE</text>
  <text x="823" y="151" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="18" font-weight="600" fill="#1b2421">Subah 500 the, doodh wale ko 260 diye...</text>
  <circle cx="866" cy="285" r="73" fill="url(#orb)"/>
  <rect x="851" y="250" width="30" height="54" rx="15" fill="none" stroke="#fff" stroke-width="7"/>
  <path d="M836 281v7a30 30 0 0 0 60 0v-7M866 318v20m-19 0h38" fill="none" stroke="#fff" stroke-width="7" stroke-linecap="round"/>
  <rect x="977" y="205" width="486" height="46" rx="15" fill="#fffdf7" stroke="#d5e0db"/>
  <rect x="977" y="263" width="486" height="46" rx="15" fill="#fffdf7" stroke="#d5e0db"/>
  <rect x="977" y="321" width="486" height="46" rx="15" fill="#e6f3ed" stroke="#b7d7cb"/>
  <g font-family="Inter,Segoe UI,Arial,sans-serif" font-size="17" fill="#24322e">
    <text x="1000" y="234">Shuru ki rakam</text><text x="1435" y="234" text-anchor="end" font-weight="700">Rs 500</text>
    <text x="1000" y="292">Galle se diye</text><text x="1435" y="292" text-anchor="end" font-weight="700">Rs 260</text>
    <text x="1000" y="350">Andaaza ? confirm ke baad</text><text x="1435" y="350" text-anchor="end" font-weight="750" fill="#07564c">Rs 4,420</text>
  </g>
</g>
<text x="1190" y="466" text-anchor="middle" font-family="Inter,Segoe UI,Arial,sans-serif" font-size="15" fill="#5f6d68">VOICE FIRST  /  REVIEW BEFORE WRITE  /  YOUR SHOP'S HISTORY</text>
</svg>`;

const turn = String.raw`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1440 510" role="img" aria-labelledby="title desc">
<title id="title">One close turn in BolDukaan</title>
<desc id="desc">The owner speaks one close sentence, reviews four rows, says haan, and sees a saved estimate of Rs 4,420 with Rs 150 UPI still to classify.</desc>
<style>
  text{font-family:Inter,Segoe UI,Arial,sans-serif;fill:#15231f}
  .small{font-size:15px;fill:#596762}.body{font-size:18px}.label{font-size:14px;font-weight:750;letter-spacing:1.2px;fill:#52615d}
  .panel{fill:#fff;stroke:#d6e2dc;stroke-width:2}.line{stroke:#d4e0da;stroke-width:3;fill:none;stroke-linecap:round;stroke-linejoin:round}
  .focus{fill:#e7f4ee;opacity:0;animation:focus 12s ease-in-out infinite}
  #focus1{animation-delay:0s}#focus2{animation-delay:3s}#focus3{animation-delay:6s}#focus4{animation-delay:9s}
  .dot{fill:#6438d8;animation:ping 1.5s ease-in-out infinite}
  @keyframes focus{0%,20%{opacity:.9}24%,100%{opacity:0}}
  @keyframes ping{50%{transform:scale(1.35);opacity:.55}}
  @media (prefers-reduced-motion:reduce){.focus,.dot{animation:none}.focus{opacity:.18}}
</style>
<rect width="1440" height="510" rx="28" fill="#fffdf7"/>
<text x="48" y="46" class="label">ONE CLOSE  /  FOUR ROWS  /  ONE CONFIRMATION</text>
<path d="M350 250H405M710 250H765M930 250H985" class="line"/>
<path d="M394 241l12 9-12 9M754 241l12 9-12 9M974 241l12 9-12 9" class="line"/>
<g>
  <rect x="40" y="86" width="310" height="328" rx="24" class="panel"/>
  <rect x="50" y="96" width="290" height="308" rx="19" class="focus" id="focus1"/>
  <text x="67" y="130" class="label">01  BOLE</text>
  <circle cx="82" cy="182" r="5" class="dot"/>
  <text x="101" y="188" class="small">Subah 500 the, doodh wale ko</text>
  <text x="67" y="218" class="small">260 diye, Ramesh ne 150</text>
  <text x="67" y="248" class="small">purana udhaar cash diya, aur ab</text>
  <text x="67" y="278" class="small">galle mein 4200 hain.</text>
  <rect x="67" y="315" width="255" height="60" rx="17" fill="#064e45"/>
  <path d="M190 331v23m-13-11a13 13 0 0 0 26 0m-13 20v5" stroke="#fff" stroke-width="4" fill="none" stroke-linecap="round"/>
</g>
<g>
  <rect x="405" y="86" width="305" height="328" rx="24" class="panel"/>
  <rect x="415" y="96" width="285" height="308" rx="19" class="focus" id="focus2"/>
  <text x="432" y="130" class="label">02  REVIEW</text>
  <g class="body">
    <text x="432" y="176">Shuru ki rakam</text><text x="680" y="176" text-anchor="end" font-weight="700">500</text>
    <text x="432" y="220">Galle se diye</text><text x="680" y="220" text-anchor="end" font-weight="700">260</text>
    <text x="432" y="264">Purana udhaar cash jama</text><text x="680" y="264" text-anchor="end" font-weight="700">150</text>
    <text x="432" y="308">Aakhiri ginti</text><text x="680" y="308" text-anchor="end" font-weight="700">4,200</text>
  </g>
  <text x="432" y="364" class="small">Kuch save nahi hota abhi.</text>
</g>
<g>
  <rect x="765" y="86" width="165" height="328" rx="24" class="panel"/>
  <rect x="775" y="96" width="145" height="308" rx="19" class="focus" id="focus3"/>
  <text x="787" y="130" class="label">03  HAAN</text>
  <circle cx="847" cy="245" r="53" fill="#064e45"/>
  <path d="m822 246 17 18 34-40" fill="none" stroke="#fff" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
  <text x="847" y="333" text-anchor="middle" class="body" font-weight="700">Ek baar</text>
  <text x="847" y="361" text-anchor="middle" class="small">poora close</text>
</g>
<g>
  <rect x="985" y="86" width="415" height="328" rx="24" class="panel"/>
  <rect x="995" y="96" width="395" height="308" rx="19" class="focus" id="focus4"/>
  <text x="1015" y="130" class="label">04  SAVED  /  2026-11-30</text>
  <text x="1015" y="211" font-size="17" font-weight="700">Estimated paid sales</text>
  <text x="1015" y="273" font-size="48" font-weight="750" fill="#07564c">Rs 4,420</text>
  <rect x="1015" y="303" width="350" height="55" rx="16" fill="#fff3d8"/>
  <text x="1033" y="337" font-size="17" font-weight="700" fill="#713c00">UPI still to classify: Rs 150</text>
  <text x="1015" y="384" class="small">Dated record ? zero bills today</text>
</g>
<text x="720" y="470" text-anchor="middle" class="small">Classify Rs 350 as today's sale; leave Rs 150 unclassified. The estimate and screenshots share this sequence.</text>
</svg>`;

await mkdir(output, { recursive: true });
await writeFile(resolve(output, 'hero.svg'), hero, 'utf8');
await writeFile(resolve(output, 'voice-turn.svg'), turn, 'utf8');
console.log('Wrote docs/readme/hero.svg and docs/readme/voice-turn.svg');
