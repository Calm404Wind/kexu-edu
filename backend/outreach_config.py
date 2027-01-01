"""Only public labels and the numeric admission cohort reach the family site."""
import os
import re
import core
import engine as E
import school_year

CHANNELS = {
    'website':'官網', 'xhs':'小紅書', 'douyin':'抖音', 'video':'微信視頻號',
    'wechat':'微信', 'wechat_article':'微信公眾號', 'baidu':'百度搜索', 'offline':'線下海報',
    'referral':'朋友介紹', 'parent':'家長介紹', 'phone':'電話', 'walkin':'到校諮詢',
    'other':'其他', 'unknown':'未知',
}


def local_only():
    return core.portal_preview() and os.getenv('EDU_PORT')=='8793' and not os.getenv('EDU_LAN_IP')


def tag(value):
    """Use the same limits for generated links and submitted campaign labels."""
    text = E._text(value, '宣传标记', 64)
    if (not re.fullmatch(r'[\u3400-\u9fffA-Za-z0-9 ._-]*', text)
            or re.search(r'(?:[0-9][ ._-]*){10}', text)
            or re.search(r'(?:^www\.|\.(?:com|cn|net|org|hk|edu)(?:\.|$))', text, re.I)):
        raise E.ScheduleError('宣传标记格式有误，请从原活动链接重新打开。')
    return text


def programs():
    import family_site
    if not family_site.available():
        return []
    return [dict(id=p['id'], name=p['name'], track='中考' if p['stage']=='中考复读' else '高考')
            for p in family_site.content()['programs'] if p.get('enabled') is not False]


def admission_year():
    with core.db() as c:
        return school_year.current(c)


def public_info():
    options = programs()
    return dict(channels=[dict(key=k,label=v) for k,v in CHANNELS.items()],
                programs=options, exam_year=admission_year(),
                available=bool(options and local_only()))
