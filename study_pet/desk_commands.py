"""Recognize short, unambiguous Chinese requests that can be handled locally."""
from datetime import timedelta
import re

from .history import LOCAL_ZONE


_NUMBER = r'(?:[0-9]{1,2}|[零一二两三四五六七八九十]{1,3})'
_REMINDER = re.compile(
    rf'(?P<prefix>(?:请|帮我|请帮我)?(?:提醒我|设个提醒)[，,：: ]*)?'
    rf'(?P<day>今天|明天|后天)\s*(?P<period>凌晨|早上|上午|中午|下午|晚上)?\s*'
    rf'(?P<hour>{_NUMBER})(?:(?:点|时)(?:(?P<half>半)|(?P<minute>{_NUMBER})分?)?|[:：](?P<digital>[0-9]{{2}}))'
    rf'[，, ]*(?P<intent>请提醒我|提醒我|我要|我需要|我得)?\s*(?P<title>.+)'
)


def _number(text):
    if text.isdecimal():
        return int(text)
    digits = '零一二三四五六七八九'
    text = text.replace('两', '二')
    if text in digits and len(text) == 1:
        return digits.index(text)
    tens, sep, units = text.partition('十')
    if sep and (not tens or len(tens) == 1 and tens in digits) and (not units or len(units) == 1 and units in digits):
        return (digits.index(tens) if tens else 1) * 10 + (digits.index(units) if units else 0)
    return -1


def desk_command(text, now):
    """Return an ordinary validated-action candidate, or defer to conversation."""
    text = text.strip().rstrip('。！!').strip()
    query = re.fullmatch(r'(?:查一下|看看|查看)?我?(今天|明天)我?(?:有(?:什么|哪些)|的)(?:安排|日程|待办)[？?]?', text)
    if query:
        return {'type': 'query_schedule', 'range': 'today' if query[1] == '今天' else 'tomorrow'}
    if not text or len(text) > 125 or re.search(r'[?？\n]|(?:吗|么|呢)$|如果|假如|举例|比如|要不要|是否|怎么办|几点|不要提醒|不用提醒', text):
        return None
    pref = re.fullmatch(r'(?:请|帮我)?记住[：:，, ]*((?:我喜欢|我希望|我更喜欢|我习惯|我偏好|以后).{1,70})', text)
    style = re.fullmatch(r'(以后(?:请)?(?:回答|回复|说话|称呼我|叫我).{1,65})', text)
    if pref or style:
        return {'type': 'remember', 'kind': 'preference', 'content': (pref or style)[1]}
    todo = re.fullmatch(r'(?:请|帮我)?(?:添加|加个|加一个|记个)待办[：:，, ]*(.{2,80})', text)
    if todo and not re.search(r'今天|明天|后天|周[一二三四五六日天]|点|提醒|\d', todo[1]):
        return {'type': 'add_todo', 'title': todo[1]}
    suffix = re.search(r'[，,]\s*(?:请|记得|到时候)?提醒我$', text)
    match = _REMINDER.fullmatch(text[:suffix.start()] if suffix else text)
    if not match or not (match['prefix'] or match['intent'] or suffix):
        return None
    title = match['title'].strip()
    complex_title = r'[，,。；;]|提前|每[天周月]|改[到成]|取消|提醒|再帮我|然后|(?:一|三)刻|[0-9一二两三四五六七八九十](?:点|时|[:：])'
    if not 2 <= len(title) <= 80 or re.search(complex_title, title):
        return None
    hour = _number(match['hour'])
    minute = 30 if match['half'] else _number(match['minute'] or match['digital'] or '0')
    period = match['period']
    if not (0 <= hour <= 23 and 0 <= minute <= 59) or (period and not 1 <= hour <= 12):
        return None
    if period == '晚上' and hour == 12:
        return None
    if period in ('下午', '晚上') and hour < 12:
        hour += 12
    elif period == '凌晨' and hour == 12:
        hour = 0
    elif period == '中午':
        if hour in (1, 2):
            hour += 12
        elif hour not in (11, 12):
            return None
    elif not period and 1 <= hour <= 11 and not match['digital']:
        return None
    local = now.astimezone(LOCAL_ZONE)
    day = local.date() + timedelta(days={'今天': 0, '明天': 1, '后天': 2}[match['day']])
    return {'type': 'add_event', 'title': title, 'start_at': f'{day} {hour:02}:{minute:02}', 'remind_minutes': 0}
