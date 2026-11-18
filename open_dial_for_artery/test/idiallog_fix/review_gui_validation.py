from pathlib import Path
import os,subprocess,json
root=Path(__file__).resolve().parent
status={}
env=os.environ.copy();env['WINEDEBUG']='-all'
for name,fixture in [('standard','samples/rtms_eg25/dial_20260630_000026.log'),('artery','samples/dial_eg25/real_artery_1.29.15_start_call_stall.log')]:
 env['WINEPREFIX']=str(root/'build/wine-smoke')
 with (root/f'review_ui_{name}.txt').open('w') as output:
  result=subprocess.run(['xvfb-run','-a','wine',str(root/'build/tests/ui/smoke.exe'),str(root/'build/x64/dialLog_v1.11.11.exe'),str(root/fixture)],cwd=root,env=env,stdout=output,stderr=subprocess.STDOUT,timeout=180)
 status[name]=result.returncode
 (root/'review_gui_status.json').write_text(json.dumps(status,indent=2))
 print(name,result.returncode,flush=True)
 if result.returncode:raise SystemExit(result.returncode)
# 对已由实际 Windows 程序导出的最终构建报告再核验，不生成替代报告。
for ext in ('md','html'):
 text=(root/f'build/artery_report.{ext}').read_text(encoding='utf-8-sig')
 for token in ('证据不足','长期停留 start_call','状态证据冲突','旧格式未归因 11','NETWORK_FAILURE','不能据此确认业务 100% 可用'):
  assert token in text,(ext,token)
 assert '网络注册被明确拒绝' not in text
status['exported_reports']=0
(root/'review_gui_status.json').write_text(json.dumps(status,indent=2))
print('exported_reports',0,flush=True)
