const android = navigator.userAgentData?.platform === 'Android' || /Android/i.test(navigator.userAgent);
export const browserMicHint = 'Tap the mic or hold Ctrl + Space.';
export const flowReviewHint = 'Wispr Flow text waits for Run command or Enter.';
export const flowShortcut = android
  ? 'Tap the Flow bubble to dictate with Wispr Flow.'
  : /Mac/i.test(navigator.userAgentData?.platform ?? navigator.platform)
    ? 'Hold Fn or your configured Wispr Flow shortcut to dictate.'
    : 'Hold Ctrl + Win to dictate with Wispr Flow, or use your configured shortcut.';

export function mountWakeControl() {
  const toggle = document.getElementById('voice-wake-toggle');
  const status = document.getElementById('voice-wake-status');
  const header = document.querySelector('.topbar');
  if (toggle || status || !header) return { toggle, status };

  // Older shells can mount the same control until the app bar provides its own hooks.
  const row = document.createElement('div');
  row.className = 'topbar-inner';
  row.innerHTML = '<button id="voice-wake-toggle" class="btn" type="button" aria-pressed="false"'
    + ' aria-describedby="voice-wake-status" data-say="जगाने वाला माइक|jagane wala mic|toggle wake word">Hey BolDukaan</button>'
    + '<span id="voice-wake-status" role="status">Wake word off</span>';
  header.append(row);
  return { toggle: row.firstElementChild, status: row.lastElementChild };
}

export function createVoicePanel(settingsRoot, bubbleRoot) {
  settingsRoot.innerHTML = `
    <div class="voice-settings">
      <span class="wake-indicator" data-voice="wake-indicator" data-state="off" role="status">Mic off</span>
      <label>Speech language <select data-voice="language" data-say="बोलने की भाषा|bolne ki bhasha|speech language"></select></label>
      <button class="btn" type="button" data-voice="open" aria-expanded="false" data-say="आवाज़ के विकल्प|awaaz ke vikalp|voice options">Voice options</button>
      <button class="btn" type="button" data-voice="ears" aria-pressed="false" data-say="ears mode|start ears mode|sunne ka mode|सुनने का मोड">Ears mode</button>
    </div>
    <div class="voice-intro card" data-voice="intro" hidden>
      <strong>Speak with BolDukaan</strong>
      <p>${browserMicHint} Tap Ctrl + Space to start or stop. Browser speech recognition needs internet.</p>
      <p>Turn on Wispr Flow mode in Voice options to dictate into the command field. Review the text, then choose Run command or press Enter.</p>
      <button type="button" class="btn" data-voice="dismiss" data-say="समझ गए|samajh gaye|got it">Got it</button>
    </div>`;

  bubbleRoot.innerHTML = `
    <section class="voice-bubble" aria-label="Voice options" data-voice="bubble" popover="manual" hidden>
      <header class="voice-bubble-head">
        <strong>BolDukaan voice</strong>
        <button type="button" data-voice="close" aria-label="Close voice options" data-say="आवाज़ के विकल्प बंद करें|awaaz ke vikalp band karein|close voice options">×</button>
      </header>
      <p class="voice-bubble-status" data-voice="status" role="status"></p>
      <div class="voice-level" data-voice="meter" aria-hidden="true" hidden></div>
      <p class="voice-bubble-transcript" data-voice="transcript" hidden></p>
      <div class="voice-review" data-voice="review" hidden>
        <span class="pill voice-flow-chip">Wispr Flow dictation</span>
        <p data-voice="review-hint">Check what we heard</p>
        <p class="voice-bubble-transcript" data-voice="preview"></p>
        <button type="button" class="btn btn--primary" data-voice="use" data-say="कमांड चलाएँ|command chalayein|run command">Run command</button>
        <button type="button" class="btn" data-voice="edit" data-say="बात बदलें|baat badlein|edit command|edit">Edit</button>
      </div>
      <label class="voice-draft" data-voice="draft-label" hidden>Command
        <input type="text" data-voice="draft" maxlength="500" autocomplete="off" enterkeyhint="send" data-say="कमांड लिखें|command likhein|command field">
      </label>
      <div class="voice-bubble-actions">
        <button class="btn btn--primary" type="button" data-voice="mic" data-say="वॉइस माइक चालू करें|voice mic chalu karein|start mic">Start mic</button>
        <button class="btn" type="button" data-voice="hands" aria-pressed="false" data-say="बिना हाथ लगाए|bina haath lagaye|hands-free">Hands-free</button>
      </div>
      <label class="voice-wake">Wake word
        <select data-voice="wake" data-say="जगाने का शब्द|jagane ka shabd|wake word">
          <option data-say="बोल दुकान|BolDukaan">BolDukaan</option>
          <option data-say="भैया|bhaiya|brother">bhaiya</option>
          <option value="" data-say="कोई नहीं|koi nahi|none">None</option>
        </select>
      </label>
      <label class="voice-flow-toggle"><input type="checkbox" data-voice="flow" data-say="विस्पर फ्लो बदलें|wispr flow badlein|toggle Wispr Flow"> Wispr Flow</label>
      <label class="voice-flow-toggle" data-voice="auto-label" hidden>
        <input type="checkbox" data-voice="auto" data-say="फ्लो अपने आप चलाएँ|flow apne aap chalayein|automatically run Wispr Flow commands"> Automatically run Wispr Flow commands after a pause
      </label>
      <details data-voice="help">
        <summary data-say="विस्पर फ्लो की मदद|wispr flow ki madad|use with Wispr Flow">Use with Wispr Flow</summary>
        <p>${browserMicHint} Open Wispr Flow mode in Voice options to dictate with the Wispr Flow app.</p>
        <p>Windows: focus a text field and hold Ctrl + Win, or use your configured shortcut.</p>
        <p>Android: focus a text field and tap the Flow bubble.</p>
        <p>Review your words, then choose Run command or press Enter. Choose Edit to change the text first.</p>
      </details>
      <small>Browser speech recognition needs internet.</small>
    </section>`;
  const controls = { settingsRoot, bubbleRoot };
  for (const root of [settingsRoot, bubbleRoot]) {
    for (const node of root.querySelectorAll('[data-voice]')) controls[node.dataset.voice] = node;
  }
  return controls;
}
