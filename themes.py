import re

MOTIFS = {
    "梦境与潜意识": r"\b(dreams?|dreaming|subconscious|unconscious|nightmares?)\b",
    "记忆与身份": r"\b(memor(?:y|ies)|amnesia|identity|identities|remember|forgotten)\b",
    "虚拟现实与意识": r"\b(virtual|simulation|simulated|consciousness|alternate reality|parallel universe|mind.bending)\b",
    "毒品与犯罪组织": r"\b(drugs?|meth(?:amphetamine)?|cartels?|traffick(?:ing|ers?)|narcotics|mafia|mobster|gangsters?|cocaine|heroin|laundering)\b",
    "犯罪调查": r"\b(detectives?|investigat(?:ion|or|es?|ing)|forensic|serial killer|police|murder mystery|homicide)\b",
    "复仇与追逃": r"\b(revenge|vengeance|aveng(?:e|ing)|fugitive|manhunt|assassins?)\b",
    "龙与奇幻生物": r"\b(dragons?|toothless|hiccup|mythical creatures?|magical creatures?|berk)\b",
    "魔法与元素能力": r"\b(magic(?:al)?|wizards?|sorcerers?|elemental|bending|airbender|avatar|supernatural powers?|enchanted)\b",
    "英雄与成长冒险": r"\b(heroes|heroic|hero|quest|destiny|chosen one|save the world|journey|adventures?)\b",
    "战争与抵抗": r"\b(wars?|army|armies|soldiers?|rebellion|resistance|invasion|invaders|dictator)\b",
    "伙伴与团队": r"\b(friendship|friends|team|companions|together|bond|allies)\b",
    "时间旅行": r"\b(time.travel|time.loop|time.machine|timeline|timelines)\b",
    "太空与外星文明": r"\b(aliens?|spacecraft|spaceship|astronaut|galaxy|galactic|outer space)\b",
    "机器人与人工智能": r"\b(robots?|androids?|artificial intelligence|cyborgs?)\b",
    "末日与生存": r"\b(apocalypse|apocalyptic|post.apocalyptic|survival|survivors?|zombies?|pandemic)\b",
    "青春与校园": r"\b(teenagers?|high.school|coming.of.age|adolescen|college|classmates)\b",
    "恋爱与亲密关系": r"\b(romance|romantic|fall(?:s|ing)? in love|couple|marriage|wedding|divorce)\b",
    "体育与竞技": r"\b(sports?|athletes?|football|basketball|baseball|boxing|tournament|championship)\b",
    "音乐与舞台": r"\b(music(?:al|ian)?|singers?|singing|bands?|concert|dancing|dancers?)\b",
    "历史与王权": r"\b(kingdom|throne|emperor|dynasty|medieval|royal|princess|prince|kings?|queens?)\b",
    "医疗与疾病": r"\b(hospital|doctors?|surgeon|cancer|terminal|patients?|illness)\b",
    "家庭与亲情": r"\b(family|families|parents?|mother|father|siblings?|brothers?|sisters?)\b",
}
PATTERNS = {key: re.compile(value, re.IGNORECASE) for key, value in MOTIFS.items()}
# Common motifs are useful supporting context, but weak primary evidence.
WEIGHTS = {
    key: 0.35
    if key in ["家庭与亲情", "伙伴与团队", "医疗与疾病"]
    else 0.65
    if key == "英雄与成长冒险"
    else 1.0
    for key in MOTIFS
}
EN_MOTIFS = dict(
    zip(
        MOTIFS,
        [
            "dreams and the subconscious",
            "memory and identity",
            "virtual reality and consciousness",
            "drugs and organized crime",
            "criminal investigation",
            "revenge and pursuit",
            "dragons and mythical creatures",
            "magic and elemental abilities",
            "heroes and adventure",
            "war and resistance",
            "friendship and teamwork",
            "time travel",
            "space and alien civilizations",
            "robots and AI",
            "apocalypse and survival",
            "youth and school",
            "romance and relationships",
            "sports and competition",
            "music and performance",
            "history and royalty",
            "medicine and illness",
            "family relationships",
        ],
    )
)
