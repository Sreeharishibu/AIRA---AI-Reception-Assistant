import time
import json
import urllib.request
from django.core.management.base import BaseCommand
from aira_app.views import resolve_aira_query
from aira_app.utils import log_interaction_to_excel


class Command(BaseCommand):
    help = 'Runs the Telegram Bot for AIRA via long polling'

    def add_arguments(self, parser):
        parser.add_argument('token', type=str, help='The Telegram Bot Token from BotFather')

    def send_request(self, url, payload=None):
        try:
            if payload:
                data = json.dumps(payload).encode('utf-8')
                req = urllib.request.Request(
                    url,
                    data=data,
                    headers={'Content-Type': 'application/json'},
                    method='POST',
                )
            else:
                req = urllib.request.Request(url)

            with urllib.request.urlopen(req, timeout=40) as response:
                return json.loads(response.read().decode('utf-8'))
        except Exception as e:
            self.stdout.write(self.style.ERROR(f"API Error: {e}"))
            return {}

    def handle(self, *args, **options):
        bot_token = options['token']
        api_url = f"https://api.telegram.org/bot{bot_token}/"

        self.stdout.write(self.style.SUCCESS('Starting AIRA Telegram Bot...'))
        offset = None

        while True:
            try:
                url = api_url + "getUpdates?timeout=30"
                if offset:
                    url += f"&offset={offset}"

                result = self.send_request(url)

                if result.get("ok"):
                    for update in result["result"]:
                        offset = update["update_id"] + 1

                        if "message" in update and "text" in update["message"]:
                            chat_id = update["message"]["chat"]["id"]
                            user_text = update["message"]["text"].strip()
                            first_name = update["message"]["from"].get("first_name", "Student")

                            self.stdout.write(f"Received from {first_name}: {user_text}")

                            if user_text == "/start":
                                reply = f"Hello {first_name}! I am AIRA, the College Reception Assistant. How can I help you today?"
                                self.send_request(api_url + "sendMessage", {"chat_id": chat_id, "text": reply})
                                continue

                            self.send_request(api_url + "sendChatAction", {"chat_id": chat_id, "action": "typing"})
                            answer_text, _, matched_query_text, _ = resolve_aira_query(user_text, lang="en")

                            log_interaction_to_excel(
                                user_query=user_text,
                                matched_query=matched_query_text,
                                answer=answer_text,
                            )

                            self.send_request(api_url + "sendMessage", {"chat_id": chat_id, "text": answer_text})

            except Exception as e:
                self.stdout.write(self.style.ERROR(f"Error polling Telegram: {e}"))
                time.sleep(5)
