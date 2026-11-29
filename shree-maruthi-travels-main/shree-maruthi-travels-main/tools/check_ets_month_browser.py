"""Exercise the actual ETS monthly markup and JS in a temporary headless browser profile."""
import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def main(browser):
    template = (ROOT / "frontend/templates/admin.html").read_text(encoding="utf-8")
    start = template.index('<section class="dashboard-table-container" aria-labelledby="ets-month-heading">')
    section = template[start:template.index("</section>", start) + len("</section>")]
    js = (ROOT / "frontend/static/js/ets_month.js").read_text(encoding="utf-8")
    checks = """
    (async () => {
      const row = {id:'c1',company:'Example',company_id:'co',route:'North',branch:'b1',
        active_from:'2026-11-15',basis:'Partial month',agreed_package:'12000.00',agreed_driver_pay:'3000.00'};
      const cost = {kind:'maintenance',id:'m1',branch:'b1',day:'2026-11-17',cost:'250.00',
        description:'Tyre repair',shares:{},unallocated:'250.00'};
      const writes = [];
      let ready = true;
      window.fetch = async (path, options) => {
        if (options.method === 'PUT') writes.push([path,JSON.parse(options.body)]);
        return {ok:true,json:async()=>({success:true,data:{entries_available:ready,month:'2026-11',
          contracts:[row],companies:[],utilization:[],costs:[cost]}})};
      };
      document.querySelector('#ets-month').value='2026-11';
      await loadEtsMonth();
      const form=document.querySelector('#ets-entry-form'), f=form.elements;
      const open = label => Array.from(document.querySelectorAll('#ets-month-results button')).find(b=>b.textContent===label).click();
      open('Enter amounts');
      if (f.revenue.value || f.driver_pay.value || !f.amount.disabled) throw Error('partial month prefilled');
      f.revenue.value='6000'; f.driver_pay.value='1500'; f.reason.value='Dispatch statement';
      await form.onsubmit({preventDefault(){}});
      open('Allocate');
      if (!f.revenue.disabled || !f.driver_pay.disabled || f.amount.disabled) throw Error('cost fields');
      f.amount.value='150'; f.reason.value='Actual share per workshop receipt';
      await form.onsubmit({preventDefault(){}});
      if (writes.length!==2 || writes.some(([p])=>p!=='/api/ets/contracts/c1/months/2026-11') ||
        writes[0][1].revenue!=='6000' || writes[0][1].driver_pay!=='1500' || writes[0][1].kind!=='terms' ||
        writes[1][1].amount!=='150' || writes[1][1].source_id!=='m1') throw Error('write request');
      ready=false; await loadEtsMonth();
      if ([...document.querySelectorAll('#ets-month-results button')].some(b=>!b.disabled)) throw Error('schema readiness');
      document.body.dataset.result='ets-month-pass';
    })().catch(e=>document.body.dataset.failure=e.message);
    """
    with TemporaryDirectory(prefix="smt-ets-browser-") as directory:
        page = Path(directory) / "monthly.html"
        page.write_text("<!doctype html><meta charset=utf-8><body>" + section +
                        "<script>function etsBranch(){return 'BLR'}</script><script>" + js +
                        "</script><script>" + checks + "</script>", encoding="utf-8")
        result = subprocess.run([browser, "--headless", "--disable-gpu", "--no-first-run",
                                 "--disable-background-networking", "--disable-extensions", "--disable-sync",
                                 "--host-resolver-rules=MAP * ~NOTFOUND",
                                 "--user-data-dir=" + str(Path(directory) / "profile"), "--dump-dom", page.as_uri()],
                                capture_output=True, timeout=40, check=False)
        if result.returncode or b'<body data-result="ets-month-pass"' not in result.stdout:
            raise SystemExit("Headless browser did not confirm both entry forms and the read-only state.")
    print("Monthly ETS browser checks passed: partial amounts, split allocation and schema availability.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("browser", help="Path to the local Chrome or Edge executable")
    main(parser.parse_args().browser)
