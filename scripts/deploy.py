import json
from genlayer_py import create_client, create_account
from genlayer_py.chains import studionet
code=open('contracts/forecast_court.py','rb').read()
acct=create_account(); client=create_client(chain=studionet, account=acct)
try:
 client.fund_account(acct.address, 10**19)
except Exception as e: print('fund',e)
def fees():
 try:
  e=client.estimate_transaction_fees(); return {'distribution':e['distribution'],'feeValue':e['feeValue']}
 except Exception as ex: print('fee-estimate',ex); return None
tx=client.deploy_contract(code=code, args=[], fees=fees())
print('tx',tx)
r=client.wait_for_transaction_receipt(tx)
addr=None
try: addr=r['consensus_data']['leader_receipt'][0]['contract_address']
except Exception:
 try: addr=r.to
 except Exception: pass
print('addr',addr)
json.dump({'hash':str(tx),'address':addr},open('artifacts/deploy.json','w'),indent=2)
criteria=json.dumps([{"text":"Official source confirms the event happened","weight_bps":4000},{"text":"Event occurred before the market deadline","weight_bps":3000},{"text":"Result matches the market rules exactly","weight_bps":3000}])
h=client.write_contract(address=addr,function_name='register_market',args=['Will the demo event happen before the deadline?',criteria,80,55],value=0,fees=fees())
print('seed',h); print(client.wait_for_transaction_receipt(h))
print('counts',client.read_contract(address=addr,function_name='get_counts',args=[]))
print('market',client.read_contract(address=addr,function_name='get_market',args=[1]))
