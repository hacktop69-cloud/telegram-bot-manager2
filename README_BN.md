# Telegram Bot Manager — Ubuntu 24.04

## অন্তর্ভুক্ত
- Ubuntu 24.04 LTS Docker image
- Build-এর সময় apt-get update ও upgrade
- Python, Node.js, npm ও FFmpeg
- Python virtual environment ও requirements
- BOT_TOKEN environment variable
- BOT_MANAGER_DIR দিয়ে bot script/log directory নির্ধারণ

## Railway সেটআপ
1. Railway service-কে এই repository-র main branch-এর সাথে connect করুন।
2. Railway Variables-এ BOT_TOKEN যোগ করুন (নতুন BotFather token)।
3. Dockerfile path: Dockerfile; আলাদা start command দরকার নেই।
4. Railway Volume /data path-এ mount করুন, যাতে /data/python_bots-এর ফাইল deploy-এর পরও থাকে।
5. Deploy শেষে logs-এ "Advanced VPS Bot Manager Started." দেখুন।
6. Telegram-এ /start পাঠান।

## গুরুত্বপূর্ণ
- এটি Ubuntu 24.04 Docker container, পূর্ণাঙ্গ VPS নয়।
- apt update/upgrade image build-এর সময় চলে; runtime পরিবর্তন পরের deploy-এ থাকবে না।
- Persistent storage-এর জন্য Railway Volume দরকার।
- Bot-এ admin shell command আছে; access/token সুরক্ষিত রাখুন।
- আগের source-এ token hard-coded ছিল। পুরোনো token BotFather-এ revoke করে নতুন token ব্যবহার করুন।
