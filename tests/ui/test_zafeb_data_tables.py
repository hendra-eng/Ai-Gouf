"""Browser smoke test of shared table styles; no live accounting data or API needed.

Run from repo root after producing Tailwind CSS:
  npx tailwindcss -i src/styles/tailwind.css -o /tmp/zafeb-tailwind.css
  python tests/ui/test_zafeb_data_tables.py /tmp/zafeb-tailwind.css
Requires Python playwright and Chromium (CHROMIUM_PATH defaults to /usr/bin/chromium).
"""
from pathlib import Path
import os
import sys
from playwright.sync_api import sync_playwright

css = Path(sys.argv[1]).read_text() + "\n" + Path("src/styles/zafeb-data-tables.css").read_text()
markup = '''<!DOCTYPE html><meta charset="utf-8"><style>''' + css + '''</style>
<div style="width:800px">
<h2>Sales / shared data table</h2>
<div id="scroll" style="width:620px; overflow-x:auto">
<table id="sales" class="w-full min-w-[1100px] border-separate border-spacing-0">
<thead><tr class="bg-neutral-300"><th class="text-left"><input type="checkbox"></th>
<th class="text-left">Invoice</th><th class="text-right"><button class="flex justify-end">Gross ↕</button></th>
<th class="text-left">Customer</th></tr></thead>
<tbody><tr class="cursor-pointer [&>td]:shadow-[inset_0_-1px_0_#b4b4b4]"><td>✓</td>
<td class="text-left">INV/2026/0001</td><td class="text-right tabular-nums">Rp 10.000.000</td><td>PT TEST</td></tr></tbody></table></div>
<h2>Workbench / reports</h2>
<table class="data-table" id="generic"><thead><tr><th class="text-left"><div class="flex justify-start">Date ↕</div></th>
<th class="text-right">Amount</th></tr></thead>
<tbody><tr id="normal"><td>23 Dec 2026</td><td class="text-right">Rp 2.220.000</td></tr>
<tr id="selected" aria-selected="true" class="bg-emerald-100"><td>Selected</td><td>1</td></tr></tbody></table>
<table id="grouped" class="w-full"><thead><tr><th rowspan="2" class="sticky left-0 text-left">Account</th><th colspan="2">Period</th></tr>
<tr><th>Debit</th><th>Credit</th></tr></thead><tbody><tr><td class="pl-8" style="padding-left:32px">Indented</td><td>0</td><td>0</td></tr></tbody></table>
<table data-zafeb-table="data" id="headerless"><tbody><tr><td>Import item</td><td>Valid</td></tr></tbody></table>
<div id="invoice-preview-doc"><table id="doc"><thead><tr><th style="background:#120034;text-align:left">Invoice PDF</th></tr></thead></table></div>
<table data-zafeb-table="presentation" id="chat"><thead><tr><th style="background:#222;color:white;text-align:left">Chat answer</th></tr></thead></table>
</div>'''
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'), args=['--no-sandbox'])
    page = browser.new_page(viewport={"width": 1000, "height": 900})
    page.set_content(markup)
    def val(selector, prop):
        return page.locator(selector).first.evaluate("(e,p)=>getComputedStyle(e)[p]", prop)
    for selector in ['#sales th','#sales th:nth-child(3)','#generic th','#generic th:nth-child(2)','#grouped th','#grouped tr:nth-child(2) th']:
        assert val(selector,'textAlign') == 'center', selector
        assert val(selector,'backgroundColor') == 'rgb(212, 212, 212)', selector
        assert val(selector,'fontSize') == '12px', selector
    assert val('#sales th button','justifyContent') == 'center'
    assert val('#generic th div','justifyContent') == 'center'
    assert val('#sales tbody td:nth-child(3)','textAlign') == 'right'
    assert val('#generic tbody td:nth-child(2)','textAlign') == 'right'
    assert val('#generic tbody td','paddingTop') == '8px'
    assert val('#headerless td','fontSize') == '12px'
    assert val('#generic tbody td','borderBottomColor') == 'rgb(180, 180, 180)'
    assert val('#grouped th','position') == 'sticky'
    assert val('#grouped tbody td','paddingLeft') == '32px'
    assert page.locator('#scroll').evaluate('(e)=>e.scrollWidth>e.clientWidth')
    page.locator('#normal td').first.hover()
    assert val('#normal td','backgroundColor') == 'rgb(229, 229, 229)'
    page.locator('#selected td').first.hover()
    assert val('#selected td','backgroundColor') != 'rgb(229, 229, 229)'
    assert val('#doc th','backgroundColor') == 'rgb(18, 0, 52)'
    assert val('#doc th','textAlign') == 'left'
    assert val('#chat th','backgroundColor') == 'rgb(34, 34, 34)'
    assert val('#chat th','textAlign') == 'center'
    page.screenshot(path='/tmp/zafeb-table-ui-smoke.png',full_page=True)
    page.emulate_media(media='print')
    assert val('#sales th:nth-child(3)','textAlign') == 'right'
    assert val('#doc th','backgroundColor') == 'rgb(18, 0, 52)'
    print('PASS: headers, labels, numeric alignment, density, rules, horizontal scroll, sticky, indentation, hover, selection, document and print exceptions.')
    browser.close()
