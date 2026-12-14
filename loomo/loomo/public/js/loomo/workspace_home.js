// --- LEGACY ENTRY POINT: the "Home" Workspace (editorjs-based /app/home or similar) ---
//
// `bootinfo.home_page` defaults to "desktop" (apps/frappe/frappe/boot.py), which routes to
// a COMPLETELY different page/DOM — see desktop_launcher.js's own entry point, which is the
// one that actually fires on a fresh site. This module only fires if a site's home_page has
// been reconfigured away from the default "desktop" back to a workspace named "Home", which
// is not the current default anywhere in loomo. Kept, not deleted, in case that
// configuration exists on some site — but treat desktop_launcher.js as the source of truth
// for the card-grid design; this file's markup is the OLDER, hand-written version (no
// per-icon data, static ~16-tile list) and has not been kept in sync with fixes made there.
function loomo_workspace_markup(username) {
	return `
<style>
@keyframes loomoWorkspaceDrift {
  0% { transform: translate(0, 0) scale(1); }
  50% { transform: translate(24px, -18px) scale(1.06); }
  100% { transform: translate(0, 0) scale(1); }
}
.loomo-custom-workspace .scp2:hover {
  border-color: var(--primary) !important;
  box-shadow: rgba(31, 27, 80, 0.12) 0px 4px 16px !important;
}
</style>
<div data-dc-tpl="23" style="position: relative; overflow: hidden; padding: 44px 48px 40px; background: linear-gradient(160deg, rgb(246, 242, 255) 0%, rgb(238, 241, 254) 48%, rgb(233, 246, 253) 100%); border-bottom: 1px solid var(--border-color);">
    <div data-dc-tpl="24" style="position: absolute; width: 560px; height: 560px; left: -180px; top: -280px; border-radius: 50%; background: radial-gradient(circle at 45% 45%, rgba(229, 48, 138, 0.18) 0%, rgba(139, 92, 246, 0.14) 42%, rgba(139, 92, 246, 0) 70%); filter: blur(20px); animation: 20s ease-in-out 0s infinite normal none running loomoWorkspaceDrift;"></div>
    <div data-dc-tpl="25" style="position: absolute; width: 520px; height: 520px; right: -160px; bottom: -300px; border-radius: 50%; background: radial-gradient(circle, rgba(24, 183, 232, 0.2) 0%, rgba(47, 123, 246, 0.14) 45%, rgba(47, 123, 246, 0) 72%); filter: blur(20px); animation: 24s ease-in-out 0s infinite reverse none running loomoWorkspaceDrift;"></div>

    <div data-dc-tpl="26" style="position: relative; max-width: 1240px; margin: 0px auto; display: flex; align-items: flex-end; justify-content: space-between; gap: 40px; flex-wrap: wrap;">
      <div data-dc-tpl="27" style="display: flex; flex-direction: column; gap: 14px;">
        <span data-dc-tpl="28" style="align-self: flex-start; padding: 7px 16px; border-radius: 999px; background: rgba(255, 255, 255, 0.8); border: 1px solid rgba(79, 70, 229, 0.18); color: var(--indigo-600); font-size: 11px; font-weight: 700; letter-spacing: 0.14em; text-transform: uppercase;">Workspace</span>
        <h1 data-dc-tpl="29" style="margin: 0px; font-family: var(--font-display); font-size: 38px; line-height: 1.1; letter-spacing: -0.02em; font-weight: 700; color: var(--text-strong);">Good morning, ${username}</h1>
        <p data-dc-tpl="30" style="margin: 0px; max-width: 520px; font-size: 15px; line-height: 1.6; color: var(--text-muted);">All your LOOMO applications in one place. Pick a module to continue.</p>
      </div>
    </div>
  </div>

  <main data-dc-tpl="31" style="max-width: 1240px; margin: 0px auto; padding: 40px 48px 64px; display: flex; flex-direction: column; gap: 44px; position: relative;">

    <section data-dc-tpl="32" style="display: flex; flex-direction: column; gap: 18px;">
      <div data-dc-tpl="33" style="display: flex; align-items: center; gap: 14px;">
        <span data-dc-tpl="34" style="width: 26px; height: 3px; border-radius: 999px; background: linear-gradient(90deg, rgb(176, 58, 11), rgb(245, 158, 11));"></span>
        <h2 data-dc-tpl="35" style="margin: 0px; font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-strong);">Finance</h2>
      </div>
      <div data-dc-tpl="36" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px;">
        <a data-dc-tpl="37" href="/app/accounting" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="38" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(176, 58, 11, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(176, 58, 11) 0%, rgb(217, 96, 15) 100%); box-shadow: rgba(176, 58, 11, 0.26) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="book-open" aria-hidden="true" data-dc-tpl="39" style="width: 14px; height: 14px;" class="lucide lucide-book-open"><path d="M12 5v16"></path><path d="M20.001 19A2 2 0 0022 17V5a2 2 0 00-1.999-2L16 3.002A5 5 0 0012 5a5 5 0 00-4-2H4a2 2 0 00-2 2v12a2 2 0 001.999 2H8a5 5 0 014 2 5 5 0 014-2z"></path></svg></span></span>
          <div data-dc-tpl="40">
            <div data-dc-tpl="41" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Accounting</div>
            <div data-dc-tpl="42" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Ledgers, invoices, payments</div>
          </div>
        </a>
        <a data-dc-tpl="43" href="/app/assets" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="44" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(146, 64, 14, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(146, 64, 14) 0%, rgb(217, 119, 6) 100%); box-shadow: rgba(146, 64, 14, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="layers" aria-hidden="true" data-dc-tpl="45" style="width: 14px; height: 14px;" class="lucide lucide-layers"><path d="M12.83 2.18a2 2 0 0 0-1.66 0L2.6 6.08a1 1 0 0 0 0 1.83l8.58 3.91a2 2 0 0 0 1.66 0l8.58-3.9a1 1 0 0 0 0-1.83z"></path><path d="M2 12a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 12"></path><path d="M2 17a1 1 0 0 0 .58.91l8.6 3.91a2 2 0 0 0 1.65 0l8.58-3.9A1 1 0 0 0 22 17"></path></svg></span></span>
          <div data-dc-tpl="46">
            <div data-dc-tpl="47" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Assets</div>
            <div data-dc-tpl="48" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Fixed assets and depreciation</div>
          </div>
        </a>
        <a data-dc-tpl="49" href="/app/human-resources" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="50" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(162, 28, 175, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(162, 28, 175) 0%, rgb(229, 48, 138) 100%); box-shadow: rgba(162, 28, 175, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="building-2" aria-hidden="true" data-dc-tpl="51" style="width: 14px; height: 14px;" class="lucide lucide-building-2"><path d="M10 12h4"></path><path d="M10 8h4"></path><path d="M14 21v-3a2 2 0 0 0-4 0v3"></path><path d="M6 10H4a2 2 0 0 0-2 2v7a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-2"></path><path d="M6 21V5a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v16"></path></svg></span></span>
          <div data-dc-tpl="52">
            <div data-dc-tpl="53" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Organization</div>
            <div data-dc-tpl="54" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Companies, cost centers, teams</div>
          </div>
        </a>
      </div>
    </section>

    <section data-dc-tpl="55" style="display: flex; flex-direction: column; gap: 18px;">
      <div data-dc-tpl="56" style="display: flex; align-items: center; gap: 14px;">
        <span data-dc-tpl="57" style="width: 26px; height: 3px; border-radius: 999px; background: linear-gradient(90deg, rgb(15, 122, 70), rgb(23, 164, 92));"></span>
        <h2 data-dc-tpl="58" style="margin: 0px; font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-strong);">Operations</h2>
      </div>
      <div data-dc-tpl="59" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px;">
        <a data-dc-tpl="60" href="/app/stock" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="61" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(15, 122, 70, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(15, 122, 70) 0%, rgb(23, 164, 92) 100%); box-shadow: rgba(15, 122, 70, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="package" aria-hidden="true" data-dc-tpl="62" style="width: 14px; height: 14px;" class="lucide lucide-package"><path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"></path><path d="M12 22V12"></path><polyline points="3.29 7 12 12 20.71 7"></polyline><path d="m7.5 4.27 9 5.15"></path></svg></span></span>
          <div data-dc-tpl="63">
            <div data-dc-tpl="64" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Stock</div>
            <div data-dc-tpl="65" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Warehouses and inventory</div>
          </div>
        </a>
        <a data-dc-tpl="66" href="/app/manufacturing" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="67" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(17, 94, 89, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(17, 94, 89) 0%, rgb(13, 148, 136) 100%); box-shadow: rgba(17, 94, 89, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="factory" aria-hidden="true" data-dc-tpl="68" style="width: 14px; height: 14px;" class="lucide lucide-factory"><path d="M12 16h.01"></path><path d="M16 16h.01"></path><path d="M3 19a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V8.5a.5.5 0 0 0-.769-.422l-4.462 2.844A.5.5 0 0 1 15 10.5v-2a.5.5 0 0 0-.769-.422L9.77 10.922A.5.5 0 0 1 9 10.5V5a2 2 0 0 0-2-2H5a2 2 0 0 0-2 2z"></path><path d="M8 16h.01"></path></svg></span></span>
          <div data-dc-tpl="69">
            <div data-dc-tpl="70" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Manufacturing</div>
            <div data-dc-tpl="71" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Work orders and BOMs</div>
          </div>
        </a>
        <a data-dc-tpl="72" href="/app/buying" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="73" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(22, 101, 52, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(22, 101, 52) 0%, rgb(34, 163, 74) 100%); box-shadow: rgba(22, 101, 52, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="tag" aria-hidden="true" data-dc-tpl="74" style="width: 14px; height: 14px;" class="lucide lucide-tag"><path d="M12.586 2.586A2 2 0 0 0 11.172 2H4a2 2 0 0 0-2 2v7.172a2 2 0 0 0 .586 1.414l8.704 8.704a2.426 2.426 0 0 0 3.42 0l6.58-6.58a2.426 2.426 0 0 0 0-3.42z"></path><circle cx="7.5" cy="7.5" r=".5" fill="currentColor"></circle></svg></span></span>
          <div data-dc-tpl="75">
            <div data-dc-tpl="76" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Buying</div>
            <div data-dc-tpl="77" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Suppliers and purchase orders</div>
          </div>
        </a>
        <a data-dc-tpl="78" href="/app/subcontracting" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="79" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(4, 120, 87, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(4, 120, 87) 0%, rgb(16, 185, 129) 100%); box-shadow: rgba(4, 120, 87, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="repeat" aria-hidden="true" data-dc-tpl="80" style="width: 14px; height: 14px;" class="lucide lucide-repeat"><path d="m17 2 4 4-4 4"></path><path d="M3 11v-1a4 4 0 0 1 4-4h14"></path><path d="m7 22-4-4 4-4"></path><path d="M21 13v1a4 4 0 0 1-4 4H3"></path></svg></span></span>
          <div data-dc-tpl="81">
            <div data-dc-tpl="82" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Subcontracting</div>
            <div data-dc-tpl="83" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Outsourced production flows</div>
          </div>
        </a>
        <a data-dc-tpl="84" href="/app/quality" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="85" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(14, 116, 144, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(14, 116, 144) 0%, rgb(24, 183, 232) 100%); box-shadow: rgba(14, 116, 144, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="shield-check" aria-hidden="true" data-dc-tpl="86" style="width: 14px; height: 14px;" class="lucide lucide-shield-check"><path d="M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z"></path><path d="m9 12 2 2 4-4"></path></svg></span></span>
          <div data-dc-tpl="87">
            <div data-dc-tpl="88" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Quality</div>
            <div data-dc-tpl="89" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Inspections and non-conformance</div>
          </div>
        </a>
        <a data-dc-tpl="90" href="/app/projects" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="91" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(30, 58, 138, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(30, 58, 138) 0%, rgb(47, 123, 246) 100%); box-shadow: rgba(30, 58, 138, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="kanban" aria-hidden="true" data-dc-tpl="92" style="width: 14px; height: 14px;" class="lucide lucide-kanban"><path d="M5 3v14"></path><path d="M12 3v8"></path><path d="M19 3v18"></path></svg></span></span>
          <div data-dc-tpl="93">
            <div data-dc-tpl="94" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Projects</div>
            <div data-dc-tpl="95" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Tasks, timesheets, delivery</div>
          </div>
        </a>
      </div>
    </section>

    <section data-dc-tpl="96" style="display: flex; flex-direction: column; gap: 18px;">
      <div data-dc-tpl="97" style="display: flex; align-items: center; gap: 14px;">
        <span data-dc-tpl="98" style="width: 26px; height: 3px; border-radius: 999px; background: linear-gradient(90deg, rgb(109, 40, 217), rgb(24, 183, 232));"></span>
        <h2 data-dc-tpl="99" style="margin: 0px; font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-strong);">Sales &amp; Customers</h2>
      </div>
      <div data-dc-tpl="100" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px;">
        <a data-dc-tpl="101" href="/app/crm" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="102" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(76, 29, 149, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(76, 29, 149) 0%, rgb(124, 58, 237) 100%); box-shadow: rgba(76, 29, 149, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="pie-chart" aria-hidden="true" data-dc-tpl="103" style="width: 14px; height: 14px;" class="lucide lucide-pie-chart"><path d="M21 12c.552 0 1.005-.449.95-.998a10 10 0 0 0-8.953-8.951c-.55-.055-.998.398-.998.95v8a1 1 0 0 0 1 1z"></path><path d="M21.21 15.89A10 10 0 1 1 8 2.83"></path></svg></span></span>
          <div data-dc-tpl="104">
            <div data-dc-tpl="105" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">CRM</div>
            <div data-dc-tpl="106" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Leads, opportunities, contacts</div>
          </div>
        </a>
        <a data-dc-tpl="107" href="/app/selling" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="108" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(29, 78, 216, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(29, 78, 216) 0%, rgb(47, 123, 246) 100%); box-shadow: rgba(29, 78, 216, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="store" aria-hidden="true" data-dc-tpl="109" style="width: 14px; height: 14px;" class="lucide lucide-store"><path d="M15 21v-5a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v5"></path><path d="M17.774 10.31a1.12 1.12 0 0 0-1.549 0 2.5 2.5 0 0 1-3.451 0 1.12 1.12 0 0 0-1.548 0 2.5 2.5 0 0 1-3.452 0 1.12 1.12 0 0 0-1.549 0 2.5 2.5 0 0 1-3.77-3.248l2.889-4.184A2 2 0 0 1 7 2h10a2 2 0 0 1 1.653.873l2.895 4.192a2.5 2.5 0 0 1-3.774 3.244"></path><path d="M4 10.95V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-8.05"></path></svg></span></span>
          <div data-dc-tpl="110">
            <div data-dc-tpl="111" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Selling</div>
            <div data-dc-tpl="112" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Quotations and sales orders</div>
          </div>
        </a>
        <a data-dc-tpl="113" href="/app/support" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="114" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(190, 24, 93, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(190, 24, 93) 0%, rgb(229, 48, 138) 100%); box-shadow: rgba(190, 24, 93, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="life-buoy" aria-hidden="true" data-dc-tpl="115" style="width: 14px; height: 14px;" class="lucide lucide-life-buoy"><circle cx="12" cy="12" r="10"></circle><path d="m4.93 4.93 4.24 4.24"></path><path d="m14.83 9.17 4.24-4.24"></path><path d="m14.83 14.83 4.24 4.24"></path><path d="m9.17 14.83-4.24 4.24"></path><circle cx="12" cy="12" r="4"></circle></svg></span></span>
          <div data-dc-tpl="116">
            <div data-dc-tpl="117" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Support</div>
            <div data-dc-tpl="118" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Issues and service levels</div>
          </div>
        </a>
      </div>
    </section>

    <section data-dc-tpl="119" style="display: flex; flex-direction: column; gap: 18px;">
      <div data-dc-tpl="120" style="display: flex; align-items: center; gap: 14px;">
        <span data-dc-tpl="121" style="width: 26px; height: 3px; border-radius: 999px; background: linear-gradient(90deg, rgb(79, 70, 229), rgb(37, 99, 235));"></span>
        <h2 data-dc-tpl="122" style="margin: 0px; font-family: var(--font-display); font-size: 15px; font-weight: 700; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text-strong);">Platform</h2>
      </div>
      <div data-dc-tpl="123" style="display: grid; grid-template-columns: repeat(auto-fill, minmax(230px, 1fr)); gap: 16px;">
        <a data-dc-tpl="124" href="/app/home" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="125" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(67, 56, 202, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(67, 56, 202) 0%, rgb(79, 70, 229) 100%); box-shadow: rgba(67, 56, 202, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="home" aria-hidden="true" data-dc-tpl="126" style="width: 14px; height: 14px;" class="lucide lucide-home"><path d="M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8"></path><path d="M3 10a2 2 0 0 1 .709-1.528l7-6a2 2 0 0 1 2.582 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"></path></svg></span></span>
          <div data-dc-tpl="127">
            <div data-dc-tpl="128" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Home</div>
            <div data-dc-tpl="129" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Your default workspace</div>
          </div>
        </a>
        <a data-dc-tpl="130" href="/app/build" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="131" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(55, 48, 163, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(55, 48, 163) 0%, rgb(99, 102, 241) 100%); box-shadow: rgba(55, 48, 163, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="box" aria-hidden="true" data-dc-tpl="132" style="width: 14px; height: 14px;" class="lucide lucide-box"><path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z"></path><path d="m3.3 7 8.7 5 8.7-5"></path><path d="M12 22V12"></path></svg></span></span>
          <div data-dc-tpl="133">
            <div data-dc-tpl="134" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Framework</div>
            <div data-dc-tpl="135" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Doctypes, roles, workflows</div>
          </div>
        </a>
        <a data-dc-tpl="136" href="/app/build" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="137" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(71, 85, 105, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(71, 85, 105) 0%, rgb(100, 116, 139) 100%); box-shadow: rgba(71, 85, 105, 0.22) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="boxes" aria-hidden="true" data-dc-tpl="138" style="width: 14px; height: 14px;" class="lucide lucide-boxes"><path d="M2.97 12.92A2 2 0 0 0 2 14.63v3.24a2 2 0 0 0 .97 1.71l3 1.8a2 2 0 0 0 2.06 0L12 19v-5.5l-5-3-4.03 2.42Z"></path><path d="m7 16.5-4.74-2.85"></path><path d="m7 16.5 5-3"></path><path d="M7 16.5v5.17"></path><path d="M12 13.5V19l3.97 2.38a2 2 0 0 0 2.06 0l3-1.8a2 2 0 0 0 .97-1.71v-3.24a2 2 0 0 0-.97-1.71L17 10.5l-5 3Z"></path><path d="m17 16.5-5-3"></path><path d="m17 16.5 4.74-2.85"></path><path d="M17 16.5v5.17"></path><path d="M7.97 4.42A2 2 0 0 0 7 6.13v4.37l5 3 5-3V6.13a2 2 0 0 0-.97-1.71l-3-1.8a2 2 0 0 0-2.06 0l-3 1.8Z"></path><path d="M12 8 7.26 5.15"></path><path d="m12 8 4.74-2.85"></path><path d="M12 13.5V8"></path></svg></span></span>
          <div data-dc-tpl="139">
            <div data-dc-tpl="140" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Frappe Framework</div>
            <div data-dc-tpl="141" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">Developer tooling</div>
          </div>
        </a>
        <a data-dc-tpl="142" href="/app/erpnext-settings" class="scp2" style="display: flex; flex-direction: column; gap: 14px; padding: 20px; border-radius: 20px; background: var(--surface); border: 1px solid var(--border-color); box-shadow: rgba(31, 27, 80, 0.06) 0px 2px 8px; text-decoration: none; transition: box-shadow 160ms cubic-bezier(0.2, 0, 0, 1), border-color 160ms;">
          <span data-dc-tpl="143" style="width: 48px; height: 48px; border-radius: 14px; display: grid; place-items: center; background: rgba(49, 46, 129, 0.12);"><span style="width: 28px; height: 28px; border-radius: 8px; display: grid; place-items: center; color: white; background: linear-gradient(160deg, rgb(49, 46, 129) 0%, rgb(79, 70, 229) 100%); box-shadow: rgba(49, 46, 129, 0.24) 0px 6px 16px;"><svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" data-lucide="settings" aria-hidden="true" data-dc-tpl="144" style="width: 14px; height: 14px;" class="lucide lucide-settings"><path d="M9.671 4.136a2.34 2.34 0 0 1 4.659 0 2.34 2.34 0 0 0 3.319 1.915 2.34 2.34 0 0 1 2.33 4.033 2.34 2.34 0 0 0 0 3.831 2.34 2.34 0 0 1-2.33 4.033 2.34 2.34 0 0 0-3.319 1.915 2.34 2.34 0 0 1-4.659 0 2.34 2.34 0 0 0-3.32-1.915 2.34 2.34 0 0 1-2.33-4.033 2.34 2.34 0 0 0 0-3.831A2.34 2.34 0 0 1 6.35 6.051a2.34 2.34 0 0 0 3.319-1.915"></path><circle cx="12" cy="12" r="3"></circle></svg></span></span>
          <div data-dc-tpl="145">
            <div data-dc-tpl="146" style="font-size: 15px; font-weight: 600; color: var(--text-strong);">Settings</div>
            <div data-dc-tpl="147" style="margin-top: 3px; font-size: 12.5px; color: var(--text-muted);">System and module setup</div>
          </div>
        </a>
      </div>
    </section>
  </main>
`;
}

function bind_loomo_workspace_links($custom) {
	// Make links work cleanly via frappe router instead of a full page reload
	$custom.find('a').off('click.loomo').on('click.loomo', function (e) {
		let href = $(this).attr('href');
		if (href && href.startsWith('/app')) {
			e.preventDefault();
			frappe.set_route(href);
		}
	});
}

function render_loomo_home() {
	let $wrapper = $('.layout-main-section');
	if ($wrapper.length === 0) {
		setTimeout(render_loomo_home, 50);
		return;
	}

	// Hide standard page components
	$('.page-head').hide();
	$('#editorjs').hide();
	$('.workspace-skeleton').hide();

	let $custom = $wrapper.find('.loomo-custom-workspace');
	$custom.remove(); {
		let username = frappe.session.user_fullname || 'User';
		$custom = $(`<div class="loomo-custom-workspace w-full" style="min-height: 100vh; font-family: var(--font-ui); color: var(--text-body); background: linear-gradient(rgb(251, 250, 254) 0%, rgb(244, 248, 255) 100%);"></div>`)
			.html(loomo_workspace_markup(username));
		$wrapper.append($custom);
		bind_loomo_workspace_links($custom);
	}
	$custom.show();
}

function remove_loomo_home() {
	$('.loomo-custom-workspace').hide();
	$('.page-head').show();
	$('#editorjs').show();
	$('.workspace-skeleton').show();
}

$(document).on('page-change', () => {
	let route = frappe.get_route();
	if (route && route[0] === 'workspace' && route[1] === 'Home') {
		render_loomo_home();
	} else {
		remove_loomo_home();
	}
});
