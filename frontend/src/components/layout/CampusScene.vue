<template>
  <svg viewBox="0 0 640 360" fill="none" aria-hidden="true" class="campus-scene">
    <defs>
      <linearGradient id="skyline" x1="0" y1="0" x2="0.7" y2="1">
        <stop stop-color="#698fdc"/><stop offset="1" stop-color="#4169bb"/>
      </linearGradient>
      <linearGradient id="lawn" x2="0.2" y2="1">
        <stop stop-color="#84c7b8"/><stop offset="1" stop-color="#49a2a2"/>
      </linearGradient>
      <pattern id="windows" width="29" height="32" patternUnits="userSpaceOnUse">
        <path fill="#6795d7" d="M3 2h18v21H3z"/><path fill="#3966b1" d="M3 2h18v4H3zM3 6h3v17H3z"/>
        <path d="M12 4v19" stroke="#b9d6fa" stroke-width="1.6"/>
      </pattern>
      <g id="tree">
        <path d="M-16-29Q-13-69 0-70t16 42Q18-9 1-8t-17-21" fill="currentColor"/>
        <path d="M0 0v-47m0 15-6-8m6 18 7-10" stroke="#256485" stroke-width="2.5" stroke-linecap="round"/>
      </g>
      <g id="bush">
        <path d="M-27 0Q-30-23-13-19C-10-38 11-38 12-20Q32-22 28 0" fill="currentColor"/>
      </g>
      <g id="wing">
        <path d="m0 49 162-38 56 27v116H0Z" fill="#adc9ed"/>
        <path d="M0 49h164v105H0z" fill="#fafcff"/>
        <path d="M0 51h164v8H0z" fill="#d4e4f7"/>
        <path d="M12 65h143v91H12z" fill="url(#windows)"/>
        <path d="M0 89h164v5H0zM0 120h164v5H0z" fill="#d6e8f9"/>
        <path d="m-6 49 32-27h142l7 27Z" fill="#658bd0"/>
        <path d="M-6 49h178" stroke="#375d9f" stroke-width="6"/>
      </g>
    </defs>
    <circle cx="481" cy="80" r="44" fill="#ffdb97"/>
    <path d="M425 103h140q-2-14-20-13c-3-25-34-28-42-9q-22-9-32 12-31-7-46 10M65 90h146q-9-16-46-11c-8-28-42-27-51-6q-14-7-24 8-22 0-25 9M270 31h75q-11-9-26-7c-3-13-25-13-29 0q-15-1-20 7" fill="#fff" opacity=".85"/>
    <path d="M186 129q8-3 12 4 3-11 12-12m-61 24q7-1 10 4 1-8 8-9m219-76q9-3 14 5 2-11 11-13" stroke="#4778bc" stroke-width="2.7" stroke-linecap="round"/>
    <path fill="#cedff6" d="M0 202q33-37 80-27 142 28 250-23t192 8q85 31 118-16v172H0Z"/>
    <path fill="#a3c6e8" d="M0 188q40 12 61 30t149-7q99-32 180 5 48 15 139-21t111-8v135H0Z"/>
    <g color="#79baba">
      <use href="#tree" x="69" y="260"/><use href="#tree" x="48" y="278"/>
      <use href="#tree" x="576" y="243"/><use href="#tree" x="598" y="259"/>
    </g>
    <path fill="url(#lawn)" d="M0 290q315-47 640-8v78H0z"/>
    <use href="#wing" x="102" y="136"/><use href="#wing" transform="translate(545 136) scale(-1 1)"/>
    <path d="M241 137h163v155H241z" fill="#c4d9f5"/>
    <path d="M251 143h142v146H251z" fill="#fffaf0"/>
    <path d="M258 160h126v109H258z" fill="url(#windows)"/>
    <path d="M290 97h64v188h-64z" fill="#fffaf0"/>
    <path d="M322 96V38" stroke="#3561a6" stroke-width="3"/>
    <path d="M323 38q22 8 41 0v21q-18 8-41 0z" fill="#f78565"/>
    <path d="m278 100 44-34 44 34Z" fill="url(#skyline)"/>
    <path d="M282 99h80v7h-80z" fill="#315897"/>
    <circle cx="322" cy="132" r="18" fill="#fff" stroke="#5680be" stroke-width="4"/>
    <path d="M322 120v12l8 4" stroke="#315897" stroke-width="3" stroke-linecap="round"/>
    <path d="M231 164h182v8H231zm-2 14h186v6H229z" fill="#93b6df"/>
    <path d="M273 215h99v75h-99Z" fill="#aac7e8"/>
    <path d="M283 220h78v70h-78z" fill="url(#skyline)"/>
    <path d="M321 219v70m-24-70v70m48-70v70" stroke="#bbd6f4" stroke-width="3"/>
    <path d="M266 214h111v7H266z" fill="#fafcff"/>
    <path d="M239 292h165v6H239zm-9 8h183v6H230z" fill="#e5effb"/>
    <path d="M240 298h165v2H240zm-10 8h183v2H230z" fill="#81a4c9"/>
    <path d="M271 308h103l107 52H145z" fill="#ffebca"/>
    <g color="#358c90">
      <use href="#tree" x="122" y="288"/><use href="#tree" x="531" y="290"/>
      <use href="#bush" x="165" y="289"/><use href="#bush" x="442" y="289"/>
      <use href="#bush" x="555" y="290"/>
    </g>
    <g color="#69b69b">
      <use href="#bush" x="97" y="291"/><use href="#bush" x="202" y="292"/>
      <use href="#bush" x="486" y="288"/>
    </g>
    <g color="#287c82">
      <use href="#tree" transform="translate(56 319) scale(1.65)"/><use href="#tree" transform="translate(597 312) scale(1.45)"/>
      <use href="#bush" transform="translate(612 329) scale(1.8)"/>
    </g>
    <path d="M0 304q75-4 120 22t83 34H0ZM640 293q-63 38-158 49l-56 18h214Z" fill="#317c8f"/>
    <path d="M0 325q58-9 160 35H0Zm640-6q-65 0-123 41h123Z" fill="#276584"/>
    <path d="M113 309h39m8 0h9m300 7h48m-69 0h9" stroke="#b3ded0" stroke-width="3" stroke-linecap="round"/>
  </svg>
</template>
<style scoped>
.campus-scene { display:block; width:100%; height:auto; stroke-width:1; pointer-events:none }
</style>
