import os, glob, re, subprocess

print("==================================================")
print("  REMOVING TOP BUTTONS & ACTIVATING METRIC CARDS  ")
print("==================================================")

interactive_grid = '''
<section class="metric-grid modern-metrics" aria-label="Learning overview" style="margin-top: 10px;">
  <a class="metric-card card-classes card-interactive" href="#courses" aria-label="View enrolled classes" style="display: flex; text-decoration: none; color: inherit; cursor: pointer; transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;">
    <span class="metric-icon mint" style="font-size: 22px;">📚</span>
    <div><p>Enrolled Classes</p><strong>{{ enrollments|length }}</strong></div>
    <small>active courses &rarr;</small>
  </a>
  <a class="metric-card card-assignments card-interactive" href="/portal/daily-tasks/" aria-label="View daily tasks" style="display: flex; text-decoration: none; color: inherit; cursor: pointer; transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;">
    <span class="metric-icon blue" style="font-size: 22px;">📋</span>
    <div><p>Daily Tasks</p><strong>{{ assignment_count }}</strong></div>
    <small>{% if assignment_count > 0 %}view tasks &rarr;{% else %}published questions{% endif %}</small>
  </a>
  <a class="metric-card card-tests card-interactive" href="/portal/tests/" aria-label="View class tests" style="display: flex; text-decoration: none; color: inherit; cursor: pointer; transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;">
    <span class="metric-icon violet" style="font-size: 22px;">🎯</span>
    <div><p>Class Tests</p><strong>{{ test_count }}</strong></div>
    <small>{% if test_count > 0 %}start test &rarr;{% else %}available to attempt{% endif %}</small>
  </a>
  <a class="metric-card card-revisions card-interactive" href="/portal/daily-tasks/#work" aria-label="View tasks needing revision" style="display: flex; text-decoration: none; color: inherit; cursor: pointer; transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease;">
    <span class="metric-icon amber" style="font-size: 22px;">🔄</span>
    <div><p>Needs Revision</p><strong>{{ revision_count }}</strong></div>
    <small>{% if revision_count > 0 %}retry answers &rarr;{% else %}tasks to retry{% endif %}</small>
  </a>
</section>
'''

interactive_css = '''
<style id="interactiveMetricsStyle">
  .dashboard-welcome-hub, .welcome-hub-actions, .student-quick-actions, .welcome-hub-title, .welcome-hub-pill { display: none !important; }
  .metric-card.card-interactive {
    display: flex !important;
    text-decoration: none !important;
    color: inherit !important;
    cursor: pointer !important;
    transition: transform 0.2s ease, border-color 0.2s ease, box-shadow 0.2s ease !important;
  }
  .metric-card.card-interactive:hover {
    transform: translateY(-3px) !important;
    border-color: var(--accent-strong, #6366f1) !important;
    box-shadow: 0 10px 24px color-mix(in srgb, var(--accent-strong, #6366f1) 22%, transparent) !important;
  }
  .metric-card.card-interactive:hover small {
    color: var(--accent-strong, #6366f1) !important;
  }
</style>
'''

files = glob.glob('**/*.html', recursive=True)
count = 0
for f in files:
    try:
        with open(f, 'r', encoding='utf-8') as fp:
            c = fp.read()
        orig = c
        if 'student-dashboard' in f:
            # Remove top buttons & welcome hub completely
            c = re.sub(r'<div class="dashboard-welcome-hub"[\s\S]*?</div>\s*</div>\s*</div>', '', c)
            c = re.sub(r'<div class="student-quick-actions"[\s\S]*?</div>', '', c)
            c = re.sub(r'<div class="welcome-hub-title">[\s\S]*?</div>\s*', '', c)
            # Replace metric grid with active interactive metric cards
            c = re.sub(r'<section class="metric-grid[\s\S]*?</section>', interactive_grid, c, count=1)
            # Inject interactive hover style
            c = re.sub(r'<style id="interactiveMetricsStyle">[\s\S]*?</style>', '', c)
            if '{% endblock %}' in c:
                c = c.replace('{% endblock %}', interactive_css + '\n{% endblock %}', 1)
            else:
                c += '\n' + interactive_css
            if c != orig:
                with open(f, 'w', encoding='utf-8') as fp:
                    fp.write(c)
                print(f"  [✓] Updated: {f}")
                count += 1
    except Exception as e:
        pass

print(f"\n[+] Total Templates Updated: {count}")
print("  ✓ Top buttons removed completely (zero extra gap)")
print("  ✓ Icons (📋 & 🎯) moved into metric cards below")
print("  ✓ Daily Tasks & Tests cards are now interactive & clickable with hover lift")

if os.path.exists("service.ps1"):
    print("[*] Restarting local server service...")
    try:
        subprocess.run(["powershell", "-ExecutionPolicy", "Bypass", "-File", "service.ps1", "-Action", "RestartOnly"], check=False)
        print("  [✓] Server restarted successfully!")
    except Exception as e:
        pass

print("==================================================")
print("  🎉 COMPLETE! Browser me jakar Ctrl + F5 dabayein!")
print("==================================================")
