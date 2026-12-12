import sys
p = sys.argv[1] if len(sys.argv) > 1 else 'app.py'
s = open(p, encoding='utf-8').read()
if '/api/cookies/status' in s:
    print('already applied'); sys.exit()
anchor = "@app.route('/api/cookies', methods=['POST', 'DELETE'])\n"
new = '''@app.route('/api/cookies/status', methods=['GET'])
def api_cookies_status():
    """Tell the Settings page whether a cookies file is saved."""
    return jsonify({'success': True, 'has_cookies': os.path.isfile(COOKIE_PATH)})


'''
assert s.count(anchor) == 1, 'anchor not found'
open(p, 'w', encoding='utf-8').write(s.replace(anchor, new + anchor))
print('patched', p)
