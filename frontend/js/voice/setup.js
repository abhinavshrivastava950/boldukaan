import { insertDictation, watchDictation } from './dictation.js';
import { speechLanguageOption, speechLanguages } from './languages.js';
import { flowShortcut } from './panel.js';
import { VoiceInput } from './speech.js';

const completeKey = 'setup.complete';
const validUpi = /^[a-z0-9][a-z0-9._-]{1,127}@[a-z0-9][a-z0-9.-]{0,62}[a-z0-9]$/i;
const speechErrors = {
  'not-allowed': 'Browser mein mic ki permission dijiye. Allow karein, phir dobara try karein.',
  'service-not-allowed': 'Browser mein mic ki permission dijiye. Allow karein, phir dobara try karein.',
  'audio-capture': 'Mic connect karke dobara try karein.',
  'no-speech': 'Awaaz nahi suni. Mic ke paas namaste boliye.',
  'network': 'Internet check karke dobara try karein.',
  'language-not-supported': 'Yeh bhasha browser ke mic mein nahi chalti. Doosri bhasha chuniye.',
};

export function mountSetup(dialog, { prefs, voice, pause, create, demo, onComplete, newId }) {
  dialog.innerHTML = `
    <header class="card-head setup-heading">
      <h1 class="card-title" id="setup-title" tabindex="-1"><span lang="hi">नमस्ते!</span> BolDukaan</h1>
      <button type="button" class="btn" data-setup="close" aria-label="Close setup" data-say="सेटअप बंद करें|setup band karein|close setup">×</button>
    </header>
    <section class="setup-step" data-setup="test-step" aria-labelledby="setup-test-title">
      <h2 class="card-title" id="setup-test-title"><span lang="hi">भाषा और माइक</span> <span class="card-title-en">Language and mic</span></h2>
      <label><span lang="hi">बोलने की भाषा</span> <span class="card-title-en">Speech language</span>
        <select data-setup="language" data-say="भाषा चुनें|bhasha chunein|choose language"></select>
      </label>
      <p lang="hi">बोलिए: “नमस्ते”। ब्राउज़र पूछे तो माइक की अनुमति दें।</p>
      <div class="setup-actions">
        <button type="button" class="btn btn--primary" data-setup="test" data-say="माइक जाँचें|mic jaanchein|test mic">माइक जाँचें <span lang="en">Test mic</span></button>
        <button type="button" class="btn" data-setup="flow" data-say="विस्पर फ्लो आज़माएँ|wispr flow azmayein|try Wispr Flow">Wispr Flow आज़माएँ</button>
      </div>
      <p data-setup="transcript" class="setup-transcript" hidden><strong lang="hi">सुना</strong> <q></q></p>
      <p data-setup="mic-status" role="status"></p>
      <details class="setup-help" data-setup="troubleshoot">
        <summary data-say="माइक की मदद|mic ki madad|mic help">माइक नहीं चला? <span lang="en">Mic help</span></summary>
        <p>Browser ke site settings mein Microphone → Allow chuniye. Chrome ya Edge mein internet ke saath phir try karein. Aap type bhi kar sakte hain.</p>
      </details>
      <div class="setup-step" data-setup="flow-test" hidden>
        <p>` + flowShortcut + `</p>
        <label><span lang="hi">यहाँ “नमस्ते” बोलिए</span>
          <input type="text" data-setup="flow-input" autocomplete="off" maxlength="100" data-say="फ़्लो टेस्ट लिखें|flow test likhein|Flow test field">
        </label>
        <p data-setup="flow-status" role="status"></p>
        <p>BolDukaan mein Wispr Flow ka text pehle dikhta hai. Chalane ke liye Run command dabaiye ya Enter dabaiye.</p>
      </div>
      <div class="setup-actions">
        <button type="button" class="btn" data-setup="try-close" data-say="आज का हिसाब बंद करें|aaj ka hisaab band karein|close today">Aaj ka hisaab band karein</button>
        <button type="button" class="btn btn--primary" data-setup="next" data-say="आगे बढ़ें|aage badhein|continue|next">आगे बढ़ें <span lang="en">Continue</span></button>
      </div>
    </section>
    <section class="setup-step" data-setup="shop-step" aria-labelledby="setup-shop-title" hidden>
      <h2 class="card-title" id="setup-shop-title" tabindex="-1"><span lang="hi">अपनी दुकान शुरू करें</span> <span class="card-title-en">Start your shop</span></h2>
      <p>Apni nayi dukaan khaali se shuru hogi. Naam boliye ya likhiye.</p>
      <form class="setup-step" data-setup="form">
        <fieldset class="setup-step">
          <div class="setup-name">
            <label><span lang="hi">दुकान का नाम</span> <span class="card-title-en">Shop name</span>
              <input type="text" name="name" required maxlength="100" autocomplete="organization" data-say="दुकान का नाम लिखें|dukaan ka naam likhein|shop name field">
            </label>
            <button class="btn" type="button" data-setup="shop-mic" aria-label="Dictate shop name" data-say="दुकान का नाम बोलें|dukaan ka naam bolein|dictate shop name">बोलें</button>
          </div>
          <div class="setup-name">
            <label><span lang="hi">मालिक का नाम</span> <span class="card-title-en">Owner name</span>
              <input type="text" name="owner" required maxlength="100" autocomplete="name" data-say="मालिक का नाम लिखें|maalik ka naam likhein|owner name field">
            </label>
            <button class="btn" type="button" data-setup="owner-mic" aria-label="Dictate owner name" data-say="मालिक का नाम बोलें|maalik ka naam bolein|dictate owner name">बोलें</button>
          </div>
          <label><span lang="hi">UPI ID (वैकल्पिक)</span> <span class="card-title-en">Optional</span>
            <input type="text" name="upi" maxlength="192" inputmode="email" autocomplete="off" spellcheck="false" data-say="यूपीआई आईडी लिखें|UPI ID likhein|UPI ID field">
          </label>
          <div class="setup-actions">
            <button type="submit" class="btn btn--primary" data-say="अपनी दुकान शुरू करें|apni dukaan shuru karein|start my shop">अपनी दुकान शुरू करें</button>
            <button type="button" class="btn" data-setup="demo" data-say="डेमो दुकान देखिए|demo dukaan dekhiye|open demo shop">डेमो दुकान देखिए</button>
          </div>
        </fieldset>
      </form>
      <p data-setup="shop-status" role="status"></p>
      <p>Demo dukaan mein namoona data aur chhota tour hai.</p>
      <button type="button" class="btn" data-setup="back" data-say="वापस|wapas|back">वापस <span lang="en">Back</span></button>
    </section>`;

  const controls = Object.fromEntries(Array.from(dialog.querySelectorAll('[data-setup]'),
    (node) => [node.dataset.setup, node]));
  controls['try-close'].classList.add('btn-no-bill-close');
  const fieldset = controls.form.querySelector('fieldset');
  const fields = controls.form.elements;
  let required = prefs.get(completeKey, '') !== '1';
  let working = false;
  let target = null;
  let testSucceeded = false;
  let voiceResult = false;
  let languages;
  let draftKey;
  let draftNames;

  function notice(message) {
    const status = target === controls.transcript ? controls['mic-status'] : controls['shop-status'];
    status.textContent = message;
  }

  const recorder = new VoiceInput({
    onListening(listening) {
      if (listening && target) notice('सुन रहा है… Listening…');
    },
    onTranscript(text) {
      if (target !== controls.transcript) return;
      controls.transcript.hidden = !text;
      controls.transcript.querySelector('q').textContent = text;
    },
    onFinal(text) {
      if (!target) return;
      voiceResult = true;
      if (target === controls.transcript) {
        testSucceeded = true;
        voice.enableWakeAfterMicTest();
        controls.transcript.hidden = false;
        controls.transcript.querySelector('q').textContent = text;
        controls.troubleshoot.open = false;
        notice('माइक ठीक है। Mic working.');
      } else {
        insertDictation(target, text);
        notice('Naam mila. Dekh kar aage badhein.');
      }
    },
    onError(error) {
      if (!target) return;
      voiceResult = true;
      notice('माइक नहीं मिला। ' + (speechErrors[error] ?? 'Dobara try karein ya type karein.'));
      if (target === controls.transcript) controls.troubleshoot.open = true;
    },
    onEnd() {
      if (target && !voiceResult) notice('आवाज़ नहीं सुनी। Dobara try karein ya type karein.');
      target = null;
      controls.test.textContent = testSucceeded ? 'फिर माइक जाँचें' : 'माइक जाँचें · Test mic';
    },
  });

  function record(field) {
    if (working) return;
    if (recorder.active) {
      if (target === field) recorder.stop();
      return;
    }
    pause();
    target = field;
    voiceResult = false;
    if (field === controls.transcript) {
      controls.transcript.hidden = true;
      controls.transcript.querySelector('q').textContent = '';
      testSucceeded = false;
    } else {
      field.focus();
    }
    if (!recorder.supported || !window.isSecureContext || !navigator.onLine) {
      notice('माइक नहीं मिला। Chrome ya Edge mein HTTPS ya localhost aur internet ke saath try karein.');
      if (field === controls.transcript) controls.troubleshoot.open = true;
      target = null;
      return;
    }
    notice('माइक खुल रहा है। Browser poochhe toh Allow karein.');
    recorder.lang = controls.language.value;
    if (field === controls.transcript) controls.test.textContent = 'रोकें · Stop';
    recorder.start();
  }

  function stop() {
    target = null;
    recorder.abort();
  }

  function chooseStep(shop) {
    stop();
    controls['test-step'].hidden = shop;
    controls['shop-step'].hidden = !shop;
    (shop ? dialog.querySelector('#setup-shop-title') : controls.language).focus();
  }

  function setLanguages(list = languages) {
    languages = list;
    const options = speechLanguages(list);
    controls.language.replaceChildren(...options.map(speechLanguageOption));
    controls.language.value = options.some(([code]) => code === voice.language) ? voice.language : options[0][0];
  }

  async function select(action, upi = '', tryClose = false) {
    if (working) return;
    working = true;
    stop();
    fieldset.disabled = true;
    controls.close.disabled = controls.back.disabled = true;
    controls['shop-status'].textContent = 'दुकान खुल रही है…';
    try {
      if (!await action()) {
        controls['shop-status'].textContent = 'दुकान नहीं खुली। Internet check karke dobara try karein.';
        return;
      }
      required = false;
      prefs.set(completeKey, '1');
      controls.form.reset();
      draftNames = draftKey = null;
      dialog.close();
      onComplete({ demo: action === demo, upi, tryClose });
    } catch {
      controls['shop-status'].textContent = 'दुकान नहीं खुली। Internet check karke dobara try karein.';
    } finally {
      working = false;
      fieldset.disabled = false;
      controls.close.disabled = controls.back.disabled = false;
    }
  }

  const flowDictation = watchDictation({
    allowField: (field) => field === controls['flow-input'],
    shouldAutoSend: () => false,
    onUpdate(field, fromFlow) {
      const value = field.value.trim();
      controls['flow-status'].textContent = value ? (fromFlow ? 'Dictation mili: “' : 'Text mila: “') + value + '”' : '';
    },
  });
  controls.flow.addEventListener('click', () => {
    stop();
    controls['flow-test'].hidden = false;
    controls['flow-input'].focus();
  });
  controls.language.addEventListener('change', () => {
    testSucceeded = false;
    stop();
    voice.setLanguage(controls.language.value);
    controls['mic-status'].textContent = '';
    controls.transcript.hidden = true;
  });
  controls.test.addEventListener('click', () => record(controls.transcript));
  controls['shop-mic'].addEventListener('click', () => record(fields.name));
  controls['owner-mic'].addEventListener('click', () => record(fields.owner));
  controls.next.addEventListener('click', () => chooseStep(true));
  controls.back.addEventListener('click', () => chooseStep(false));
  controls['try-close'].addEventListener('click', () => void select(demo, '', true));
  controls.close.addEventListener('click', () => dialog.close());
  dialog.addEventListener('cancel', (event) => { if (required || working) event.preventDefault(); });
  dialog.addEventListener('close', stop);
  dialog.addEventListener('keydown', (event) => {
    if (event.code === 'Space' && event.ctrlKey && (event.target === fields.name || event.target === fields.owner)) {
      event.preventDefault();
      if (!event.repeat) record(event.target);
    }
  });
  controls.demo.addEventListener('click', () => void select(demo));
  controls.form.addEventListener('submit', (event) => {
    event.preventDefault();
    const names = { name: fields.name.value.trim(), owner: fields.owner.value.trim() };
    const upi = fields.upi.value.trim();
    if (!names.name || !names.owner) {
      controls['shop-status'].textContent = 'दुकान और मालिक का नाम लिखिए।';
      return;
    }
    if (upi && !validUpi.test(upi)) {
      controls['shop-status'].textContent = 'UPI ID check karein, ya khaali chhodein.';
      fields.upi.focus();
      return;
    }
    const key = JSON.stringify(names);
    if (draftNames !== key) {
      draftNames = key;
      draftKey = newId();
    }
    void select(() => create(names, draftKey), upi);
  });

  return {
    get required() { return required; },
    get open() { return dialog.open; },
    show() {
      if (dialog.open) return;
      pause();
      setLanguages();
      testSucceeded = false;
      controls.test.textContent = 'माइक जाँचें · Test mic';
      controls.transcript.hidden = true;
      controls.transcript.querySelector('q').textContent = '';
      controls.troubleshoot.open = false;
      controls['mic-status'].textContent = '';
      controls['flow-input'].value = '';
      flowDictation.forget(controls['flow-input']);
      controls['flow-status'].textContent = '';
      controls['flow-test'].hidden = true;
      controls['shop-status'].textContent = '';
      controls.close.hidden = required;
      dialog.showModal();
      chooseStep(false);
    },
    setLanguages,
  };
}
