/* TikTok options for the clip publishing panel. */
const selectedTikTok = ids => S.accounts.filter(a => a.platform === "tiktok" && ids.includes(a.id));

function drawTikTokOptions() {
  const box = $("#cdTikTok");
  if (!box) return;
  const ids = $$("#clipdlg [data-pacc]:checked").map(input => input.value);
  const accounts = selectedTikTok(ids);
  const key = accounts.map(a => a.id).join(",");
  if (box.dataset.key === key) return;
  box.dataset.key = key;
  box.hidden = !accounts.length;
  if (!accounts.length) { box.replaceChildren(); return; }
  const drafts = accounts.every(a => a.supports_drafts);
  box.innerHTML = `<label class="f">TikTok delivery<select id="cdTikTokMode"><option value="">Choose how to send it</option>
    <option value="draft"${drafts ? "" : " disabled"}>Draft in TikTok</option>
    <option value="direct"${accounts.length === 1 && accounts[0].supports_direct ? "" : " disabled"}>Post directly</option></select></label>
    ${drafts ? "" : `<p class="sub">Draft uploads require a TikTok app and account with draft access.</p>`}
    <div id="cdTikTokDetails"></div>`;
  $("#cdTikTokMode", box).onchange = async event => {
    const details = $("#cdTikTokDetails", box);
    if (event.target.value === "draft") {
      details.innerHTML = "<p class='sub'>Open the TikTok inbox to finish publishing after the draft arrives.</p>";
      cdLabel();
      return;
    }
    if (event.target.value !== "direct") { details.replaceChildren(); cdLabel(); return; }
    details.textContent = "Reading TikTok posting choices…";
    try {
      const result = await api(`/api/accounts/${encodeURIComponent(accounts[0].id)}/tiktok`);
      if (!details.isConnected || event.target.value !== "direct") return;
      const info = result.creator || result;
      const choices = info.privacy_level_options || info.privacy_options || info.privacy || [];
      const labels = {PUBLIC_TO_EVERYONE:"Everyone", MUTUAL_FOLLOW_FRIENDS:"Friends", FOLLOWER_OF_CREATOR:"Followers", SELF_ONLY:"Only you"};
      if (!Array.isArray(choices) || !choices.length) throw new Error("TikTok returned no available visibility options.");
      const clip = jobOf(D.jid)?.clips.find(c => c.id === D.cid);
      const title = clip ? cdVal(clip, "title") || clip.title || "" : "";
      const disabled = name => (info[name + "_off"] || info[name + "_disabled"]) ? " disabled" : "";
      details.innerHTML = `<p class="sub">${esc(info.creator_nickname || info.nickname || accounts[0].name)}</p>
        <label class="f">TikTok description<textarea data-tt="title" maxlength="2200">${esc(title)}</textarea></label>
        <label class="f">Who can watch<select data-tt="privacy"><option value="">Choose visibility</option>
        ${choices.map(value => `<option value="${esc(value)}">${esc(labels[value] || value)}</option>`).join("")}</select></label>
        <div class="row"><label class="ck"><input type="checkbox" data-tt="comment"${disabled("comment")}>Comments</label>
          <label class="ck"><input type="checkbox" data-tt="duet"${disabled("duet")}>Duet</label>
          <label class="ck"><input type="checkbox" data-tt="stitch"${disabled("stitch")}>Stitch</label></div>
        <label class="ck"><input type="checkbox" data-tt="disclose">Disclose commercial content</label>
        <div class="row" data-tt-brands hidden>
          <label class="ck"><input type="checkbox" data-tt="own_brand">Your brand</label>
          <label class="ck"><input type="checkbox" data-tt="branded">Paid partnership</label></div>
        <label class="ck"><input type="checkbox" data-tt="consent">I agree to TikTok's
          <a href="https://developers.tiktok.com/doc/content-sharing-guidelines/#required-ux-implementation-in-your-app" target="_blank" rel="noopener noreferrer">posting terms and music usage confirmation</a>.</label>`;
      $("[data-tt=disclose]", details).onchange = e => { $("[data-tt-brands]", details).hidden = !e.target.checked; };
    } catch (error) {
      if (details.isConnected) details.textContent = error.message;
    }
    cdLabel();
  };
}

function clipTikTokOptions(ids) {
  const accounts = selectedTikTok(ids);
  if (!accounts.length) return undefined;
  const mode = $("#cdTikTokMode")?.value;
  if (mode === "draft" && accounts.every(a => a.supports_drafts)) return {mode};
  if (mode !== "direct" || accounts.length !== 1 || !accounts[0].supports_direct) throw new Error("Choose how to send this clip to TikTok.");
  const value = key => $(`#cdTikTok [data-tt="${key}"]`);
  const privacy = value("privacy")?.value;
  const enabled = key => Boolean(value(key)?.checked && !value(key)?.disabled);
  if (!privacy) throw new Error("Choose who can watch the TikTok post.");
  if (!enabled("consent")) throw new Error("Confirm the TikTok posting terms.");
  const disclose = enabled("disclose");
  const own_brand = disclose && enabled("own_brand");
  const branded = disclose && enabled("branded");
  if (disclose && !own_brand && !branded) throw new Error("Choose the type of commercial content.");
  return {mode, privacy, title: value("title").value, consent:true, comment:enabled("comment"), duet:enabled("duet"),
    stitch:enabled("stitch"), disclose, own_brand, branded};
}
