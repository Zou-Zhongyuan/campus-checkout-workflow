"""Extract published aggregates from two fixed reports, never individual payments."""
from pathlib import Path
from decimal import Decimal
import hashlib
import json
import re
import argparse
import subprocess

ROOT = Path(__file__).resolve().parent
PINS = {
    'gocardless': (
        'https://assets.ctfassets.net/40w0m41bmydz/7mfnLyge2EzjiJ3SBeNQse/6033929366703fd54d7fb8cb9ab9d8f5/payment-success-index-2020.pdf',
        '11fb1550cb99913564086da48b1deefde4f149cf4de1efceaae773304539faa7'),
    'cfpb': (
        'https://files.consumerfinance.gov/f/201604_cfpb_online-payday-loan-payments.pdf',
        '2e65ed563865233a99e3fd4c1b0affc48d3ba8cf4a870925a0fe98329d04449c')
}


def load(directory, name, download):
    from pypdf import PdfReader
    url, digest = PINS[name]
    file = directory / (name + '.pdf')
    if download and not file.exists():
        directory.mkdir(exist_ok=True, parents=True)
        subprocess.run(['curl','--fail','--silent','--show-error','--location',
                        '--proto','=https','--retry','2','--output',str(file),url],check=True)
    if hashlib.sha256(file.read_bytes()).hexdigest() != digest:
        raise ValueError('Unexpected report bytes for ' + name)
    return PdfReader(file)


def parse(go, first, second):
    # The appendix repeats the Q1 2020 heading. Use only the first two columns.
    parts = go.split('0 retries 1 retry (max)')
    if len(parts) != 3:
        raise ValueError('Unexpected appendix labels')
    groups = {}
    for label, left, right in re.findall(
            r'^([A-Z-]+)\s+(\d+\.\d+)%\s+(\d+\.\d+)%', parts[-1], re.M):
        groups[label] = {'zero_retry_pct':float(left), 'max_one_pct':float(right),
                         'delta_pp':float(Decimal(right)-Decimal(left))}
    if set(groups) != {'GLOBAL','SB','MID-MARKET','ENTERPRISE','INSTALLMENTS','INVOICES','SUBSCRIPTION'}:
        raise ValueError('Unexpected group labels')
    outcomes = re.findall(r'^(\d)(?:st|nd|rd|th)\s+\d+%\s+\d+%\s+(\d+)%\s+(\d+)%',first,re.M)
    next_rates = re.findall(r'^(\d)(?:st|nd|rd|th)\s+failed request\s+(\d+)%\s+(\d+)%',second,re.M)
    if [int(r[0]) for r in outcomes] != [1,2,3,4,5] or [int(r[0]) for r in next_rates] != [1,2,3,4]:
        raise ValueError('Unexpected presentment ranks')
    return {
        'gocardless_first_pair':groups,
        'cfpb_request_outcomes':[dict(rank=int(rank),success_pct=int(s),failure_pct=int(f))
                                 for rank,s,f in outcomes],
        'cfpb_followup_given_failure':[dict(rank=int(rank),another_pct=int(a),none_pct=int(n))
                                       for rank,a,n in next_rates],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('data', type=Path)
    parser.add_argument('--download', action='store_true')
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    gc = load(args.data,'gocardless',args.download)
    cfpb = load(args.data,'cfpb',args.download)
    output = parse(gc.pages[19].extract_text(),cfpb.pages[13].extract_text(),cfpb.pages[14].extract_text())
    file = ROOT / 'reports.json'
    content = (json.dumps(output,sort_keys=True,indent=2)+'\n').encode()
    if args.check:
        if file.read_bytes() != content:
            raise SystemExit('Report extracts differ')
    else:
        file.write_bytes(content)
    print('Checked two reports, seven policy comparisons and nine presentment strata.')


if __name__ == '__main__':
    main()
