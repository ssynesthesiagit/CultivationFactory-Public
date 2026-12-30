"""Fights between cultivators, on the game's own board and with everybody's own sheet.

The game master only says that blows are about to fall, who is on which side, and whether it is a bout or in earnest: before the
passage if the player's own words lead there, after it if it came about by itself. From there on the game has it. Everybody in it gets a character
sheet made like a player's own (body.py). A player who is in it fights on the board or has it played out as a quick battle; one who only stands by
watches, or steps in. The game master is given the fight blow by blow to tell, and what it leaves behind is settled here.
"""
from __future__ import annotations

import json
import re

from . import dead, arts, bands, beasts, bets, cargo, caves, cores, days, doors, great, halls, insight, journal, mind, mortal, powers, purse, standing, treasures, vast, veins, war
from .world import COUNT, DAY, listed

BLOWS = re.compile(r"\b(fight\w*|fought|duels?|bouts?|spar(?:ring|s)?|attack\w*|strik\w+|struck|hits?|brawl\w*|clash\w*|stab\w*|slash\w*|punch\w*|kick\w*|sw[iu]ng\w*|lung\w+|blades?|swords?|sabres?|spears?|kni(?:fe|ves)|daggers?|fists?|blows?|stances?|draw(?:s|n)?|go(?:es)? (?:at|for)|cuts?|thrust\w*|ram(?:s|med)?|slam\w*|smash\w*|dr[io]ves?|charg(?:es?|ing)|throws? (?:my|him|her|them)sel(?:f|ves)|chok\w+|strangl\w+|ambush\w*|clubs?|cudgels?|sta(?:ff|ves)|axes?|hatchets?|hammers?|hooks?|arrows?|weapons?|masks?|masked|pounc\w+|leaps?|tackl\w+|beat\w*|kill\w*|murder\w*|headbutt\w*|knock\w*|shov\w+|blast\w*|rush\w*|r[ua]n(?:s|ning)? at)\b", re.I)
CASES = (  # somebody's own words, and who fights whom with them, if anybody does
    ("Cook Hu, Shen Lan, Brother Qi", "Shen Lan blocks the door with her sabre across her knees.", "I kick the stool from under her and go for her throat.", "me | Shen Lan | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Cook Hu asks what happened to your hand.", "I tell him about the night I stabbed a man at the ferry.", ""),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi says you hold your spear like a broom.", "I ask him to show me, one bout, first to fall. Then I come at him.", "me | Brother Qi | bout"),
    ("Cook Hu, Shen Lan, Old Supper (a boar as high as a cart, with one tusk)", "The reeds part on the other side of the ditch, and a wet snout comes out.", "I jump over and run my spear in behind its shoulder.", "me | Old Supper | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi has Cook Hu by the collar.", "I hit Cook Hu before he can say my name.", "me | Cook Hu | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Cook Hu tells Brother Qi that the rice is gone.", "I walk up to Shen Lan, ask for a duel and lash out at them before they can answer.", "me | Shen Lan | bout"),
    ("Cook Hu, Shen Lan, Brother Qi", "Nobody in the yard speaks.", "I draw my sword so that all of them can see it, and wait.", ""),
    ("Cook Hu, Shen Lan, Brother Qi", "The practice post stands in the rain.", "I strike the post until my knuckles bleed.", ""),
    ("Cook Hu, Shen Lan, Brother Qi", "Shen Lan and Brother Qi both want the last bowl.", "The two of them go at each other with fists and I lean on the wall and watch.", "Shen Lan | Brother Qi | blood"),
    ("Cook Hu, Shen Lan", "Two disciples circle each other in the yard. One man has a scar on his chin, the other is a girl with a spear. The scarred man spits.", "I bet a copper on the scar and watch them fight it out", "the disciple with the scar on his chin | the disciple with the spear | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Three guards come up the stairs with cudgels.", "Shen Lan and Brother Qi take them on. I hold the lamp for them.", "Shen Lan, Brother Qi | three guards with cudgels | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Shen Lan is bored.", "I tell Shen Lan to break Cook Hu's arm.", ""),
    ("Cook Hu, Shen Lan", "Two guards hold a carter by the ears at the gate.", "I run at the two of them with my spear low.", "me | two guards | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi and a man with a torn ear drag Shen Lan to the well.", "Run, Shen Lan! I go at Brother Qi, so that both of them have to deal with me.", "me | Brother Qi, the man with the torn ear | blood"),
    ("Cook Hu, Shen Lan", "There is one cart left in the yard.", "Four carters and two clerks from the tax house go at each other over it. I watch from the stairs.", "four carters | two clerks from the tax house | blood"),
    ("Cook Hu, Shen Lan", "The wine is gone.", "The porters start a brawl among themselves. I eat my rice and watch.", "three porters | three other porters | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Shen Lan and Brother Qi have drawn on each other, and neither moves.", "I step in and cut at Brother Qi's wrist.", "me, Shen Lan | Brother Qi | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Nobody will say who took the knife.", "All three of them go for one another and I get out of the way.", "Shen Lan | Brother Qi, Cook Hu | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Twenty of your sect stand behind you, and thirty bandits come over the wall.", "We take our spears and run at them.", "me, twenty disciples | thirty bandits | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Two bailiffs with cudgels have shut the gate behind the three of you.", "We go at them together!", "me, Shen Lan, Brother Qi | two bailiffs with cudgels | blood"),
    ("Cook Hu, Shen Lan", "Pirates come over the side with hooks. The dozen disciples on deck look at you.", "\"Kill them all!\"", "me, a dozen disciples | the pirates | blood"),
    ("Cook Hu, Shen Lan", "The bridge is empty in the rain.", "Two guards meet me there and draw on each other over a purse. I let them.", "the first guard | the second guard | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi sleeps with his mouth open, and nobody else is in the room.", "I kneel down beside his mat and put my knife into him.", "me | Brother Qi | ambush"),
    ("Cook Hu, Shen Lan", "Three bandits pass a jug around their fire. You and Shen Lan lie in the reeds behind them.", "We let the jug go round once more, and then we fall on them.", "me, Shen Lan | three bandits | ambush"),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi has seen the knife in your sleeve, and his hand goes to his sword.", "I throw the lamp at his face and come at him from the side.", "me | Brother Qi | blood"),
    ("Cook Hu, Shen Lan, Brother Qi", "The bandits stand in the yard with their cudgels up.", "I get over the wall before one of them can hit me.", ""),
    ("Cook Hu, Shen Lan, Brother Qi", "Brother Qi asks what you have learned.", "I let him spar with Shen Lan first, so that I can see how he moves.", "Brother Qi | Shen Lan | bout"))
ASKED = "There: {there}\nBefore: {before}\nNow: {now}\nAnswer:"
JUDGE = """You read what somebody in a story does next, and answer one question: does a fight start with it, with weapons, with blows or with an art that harms?
BLOWS: they go at somebody, or set out to, alone or with others. Or others go at each other while they look on, or because they have them do it.
NO: anything else. They ask somebody to hurt another one. They stop a fight or walk away from it, talk of one, remember one, threaten, warn, draw or clean a weapon, practise alone, or strike a thing.

""" + "\n\n".join(ASKED.format(there=there, before=before, now=now) + (" BLOWS" if sides else " NO") for there, before, now, sides in CASES)
SIDES = """You read a story in which it comes to blows. Say who fights whom: everybody on the one side | everybody on the other side | bout, ambush or blood. People who go at each other stand on different sides, and whoever goes at one of two who fight already stands with the other one. A bout is a duel, a trial or practice. Whoever is only saved, shielded or told to run stands on neither side. An ambush falls on people who know of no danger, because they sleep, do not see who is there, or trust them, and whoever springs it stands first. Anything else is blood.
Call them by name, and call the one who says "I" me, if they are in it themselves; "we" is me and whoever is with them. Somebody without a name is called by what they are, a disciple, a guard, a carter, and by what can be seen of them: the disciple with the scar, three guards with cudgels. Of many, say how many.

""" + "\n\n".join(ASKED.format(there=there, before=before, now=now) + f" {sides}" for there, before, now, sides in CASES if sides)
AGAINST = 'root ::= "Answer: " side " | " side " | " ("bout" | "ambush" | "blood")\nside ::= [a-zA-Z] [a-zA-Z0-9\', -]{1,80}'
ABLE = """Somebody in a story is about to fight. You read where it is, what has just been told, and who they are, and answer one question: have they trained their body or their breath beyond what a mortal can do?
YES: they live by fighting and are good at it: a hired duellist, a champion, a masterless swordsman, a bodyguard, a clan's sworn warrior, a killer. Or they have just done, or are known to do, what no mortal can, however poor they look.
NO: anybody else, however rough: a guard with a cudgel, a thief, a bandit, a drunk, a carter, somebody who only looks strong. On the islands of Yamato whoever carries a sword or steps into a ring for a living has hardened their body, and in the Empire a soldier or a watchman has not.

""" + "\n\n".join(f"Land: {land}\nBefore: {before}\nWho: {who}\nAnswer: {answer}" for land, before, who, answer in (
    ("The Empire", "The man lifts his cudgel and tells you to go around.", "a guard at the ferry", "NO"),
    ("The Empire", "\"Fifty taels,\" the merchant says, \"and he has never lost one.\"", "Tie Lang, the merchant's duellist, thirty, a scar through one eyebrow", "YES"),
    ("Yamato", "The other one rolls his neck. A hundred people are waiting.", "the man with the red sash, who fights in the ring at the harbour", "YES"),
    ("Yamato", "He has your fish under his arm and is looking for a way out.", "a thief", "NO"),
    ("Yamato", "Two of them step out from under the gate, hands on their hilts.", "two retainers of the Crane house", "YES"),
    ("The Northern Steppe", "He is drunk, and he has lost his boots at dice.", "a herder of forty with fists like hooves", "NO"),
    ("The Northern Steppe", "They came over the ridge at dusk and want the horses.", "four horse thieves", "NO"),
    ("Jambudvipa", "The post is as thick as a thigh. The woman's shin goes through it.", "a woman in a yellow shawl", "YES")))
LOOKS = """Two people in a story are about to fight, and somebody stands by. You read what that one does next and answer one question: do they let the two fight it out?
YES: they watch, wait, step back, cheer, bet, whisper to somebody beside them, or do something small of their own.
NO: they strike or grab one of the two, step between them, shout at them to stop, warn one of them, bargain with them, walk away, or go on to something else.

""" + "\n\n".join(f"What they do: {does}\nAnswer: {answer}" for does, answer in (
    ("I lean on the rail and watch their feet.", "YES"), ("I step between them with my hands up.", "NO"), ("I put two coppers on the tall one", "YES"), ("I tell them that the elder is coming.", "NO"),
    ("I leave them to it and go to the kitchen", "NO"), ("I ask the woman beside me who taught him that stance.", "YES"), ("I throw my cup at his head", "NO"), ("Stand well back and see who wins", "YES")))
KILLED = """You read a passage of a story that is told to "you", and answer one question about somebody who lay beaten and helpless when it began: are they dead when it ends, YES or NO?

""" + "\n\n".join(f"Who: {who}\nPassage: {passage}\nAnswer: {answer}" for who, passage, answer in (
    ("Shen Lan", "The spear goes in under her ear, and her heels stop drumming on the boards. Cook Hu goes for a bucket.", "YES"),
    ("Shen Lan", "You hold the point at her throat until she has said the name. Then you put it up and go, and behind you she spits blood and laughs.", "NO"),
    ("Old Supper", "You cut the tusk out of the boar's jaw while it is still warm. The village comes out with baskets and knives.", "YES"),
    ("Old Supper", "The boar gets its legs under it, looks at you for a long time and goes back into the reeds.", "NO"),
    ("Shen Lan", "\"Do it,\" says Shen Lan. You wipe the blade on her sleeve and ask Cook Hu what there is to eat.", "NO"),
    ("Shen Lan", "You turn your back. When you look round, Cook Hu is standing over her with the cleaver, and nobody in the yard says anything. \"Somebody had to,\" he says.", "YES")))
BREATH = """Write the breath before it and nothing more, 60 to 80 words, in short paragraphs of full sentences: how {foe} sees {name} coming, what {foe} says or reaches for, and what whoever stands around them does. {name} is "you" and is still on the way when it ends."""
FACES = """Write the breath before it and nothing more, 60 to 100 words, in short paragraphs of full sentences: how {ours} and {foe} face each other, what is said between them, and what whoever stands around does. {name} is "you" and only looks on. No blow has fallen when it ends."""
RULE = " If a disciple, a cultivator, one of the dead or a beast with a name of its own goes at {name}, or two of them go at each other, write up to the moment before the first blow lands and stop there: the game fights it out."
UNSEEN = """Write the breath before it and nothing more, 60 to 80 words, in short paragraphs of full sentences: what {foe} is doing, who knows nothing of it, and how {name} comes close. {name} is "you" and is still on the way when it ends."""
BEGUN = "\n(It comes to blows between {name} and {foe}, and the game fights that out. Nothing of it has happened yet.{sprung}{new})"
CAUGHT, NOTICED = " It is an ambush, and {caught} {have} noticed nothing of it.", " It was meant as an ambush, but {foe} noticed it in time."
STRUCK = """What {name} tried has failed, as the roll says. Write what came of it and how {foe} goes at them, and nothing more, 60 to 80 words, in short paragraphs of full sentences. {name} is "you". Stop before the first blow lands."""
FELLED = "\n({foe} stands a whole realm above {name}. It takes {foe} one movement. {end})"
FAR = "\n({foe} stands a whole realm above {name}. It takes {foe} one movement, and {name} is on the ground, hardly able to stand, and alive because {foe} let it be so. Write that.)"  # two others
SPENT = "\n({name} and {foe} have had it out today already, and it does not come to blows again. Write what keeps them apart.)"
RECORD = """FIGHT. If the passage stops where a disciple, a cultivator, one of the dead or a beast with a name of its own goes at somebody with blows or arts, or is about to land the first one, write FIGHT | who | whom | bout, ambush or blood. On each side stands everybody who fights there, by name or as the passage calls them, with commas between them: the scarred disciple, three outer disciples, forty rogue cultivators. {name} is on a side only if they are in it themselves, and people who go at each other stand on different sides. A bout is agreed on and follows the local custom. It is an ambush only if the second side learns of the danger as the first blow is already on its way, because they saw nobody or trusted them; the side that lay in wait stands first. Where the two sides have faced each other, or a threat was spoken, it is blood. If nobody fights, or only mortals do, write FIGHT | none"""
SHAPE = '"FIGHT | " cell " | " cell " | " ("bout" | "ambush" | "blood")'
# How the game master calls the light of a fight, what the board calls it, and the lamps that go with it (combat/land)
LIGHTS = {"bright as day": ("day", {"time": "day", "lights": "many"}), "half light": ("dusk", {"time": "dusk"}), "moonlight": ("moonlight", {"time": "night"}), "pitch dark": ("night", {"time": "night", "lights": "none"})}
LIGHT = """LIGHT. The game knows the hour and lights the place by it: daylight, lamps at night, dimmer under a roof. Write LIGHT | none if that fits the passage, if it says nothing of the light, or if nobody fights. Write LIGHT | bright as day only for a dark place or a dark hour that is lit up like that, LIGHT | half light if smoke, fog or a few lamps let them see only shapes, LIGHT | moonlight if they fight by the moon, and LIGHT | pitch dark if no lamp burns and nobody sees who stands where"""
TOLD = """({ours} and {foes} have fought{by}, and this is exactly how it went.{sprung}

{story}

What these arts are: {used}

{end})"""
BY = " while {name} stood by and watched"
ORDER = """Now tell that fight as {name} {saw}, {words} words, in short paragraphs of full sentences: who did what, with which art, what it looked like and what it did to a body. {name} is "you"{part}. It starts with the first blow of ROUND 1 and ends as it says under "How it ended"; whatever hung in the air before it is over. No round is ever mentioned, and nothing happens that is not written there."""
OVER = "{beaten} {are} down, beaten and breathing, and the bout is over. Everybody has seen it."
MERCY = "{beaten} {are} down, bleeding and helpless, and alive. What becomes of them is for {name} to decide{when}."
HELPLESS = " {name} lies there beaten and helpless: they can speak, and nothing else that they try comes to anything. What becomes of them is for whoever still stands to decide, and nobody decides it in this passage."
FORGOT = "({name} lay there beaten and helpless, and nobody has done anything to them. They have got back on their feet by themselves, hardly able to stand.)"
DECIDES = """It is {name}'s turn now, whose player reads this too: "I" is {name} in all four lines. {beaten} {are} beaten and helpless before {name}, and every line is what {name} does about just that: end it, let them go, or name a price for their life."""
LIES = " {beaten} {are} helpless and can do nothing about it: what {name} says they do with them now is done as they say it, and whoever is killed by it is dead when the passage ends."
HURT = "{hurt}, on the side that won, {are} on the ground too, and alive, and {winner} sees to them."
ALONE = "{winner} had gone down as well. What fought at their side was the last to stand, and it finished the fight. A few breaths later {winner} is on their feet again, hardly able to stand."
DRAWN = "Both sides are spent, and neither could bring the other down. They have let go of each other, and nothing is settled."
FELL = "The last of both sides went down in the same moment. Nobody has won, all of them lie there breathing, and nothing is settled."
CAME = " {who} only stood by at first, and then came into it {way} {whom} ({why})."
TURNED = " {who} began on the side of {whom} and then turned on them ({why})."
MANY = " Among so many, tell closely what is near {name}, and of the rest what they see of it between two breaths."
SWAYED = " Where a side is changed, the passage gives it a sentence or two of their own, in plain words: who goes over, against whom or for whom, and for what old reason. Here that is:{turned}"
COUNTS = {word: count for word, count in COUNT.items() if count > 1} | {"score": 20, "two dozen": 24, "dozens of": 36, "scores of": 60, "two hundred": 200, "three hundred": 300, "hundreds of": 300}
MIDDLE = 8  # rounds that are told one by one; of a longer fight, the first two and the last three
PARTS = re.compile(r", (?:and )?| and | & ")
CROWD = re.compile(rf"^(?:(?:the|some|an?|about|over|nearly|(?:band|troop|group|crowd) of) )*(\d+|{'|'.join(sorted(COUNTS, key=len, reverse=True))})(?:-(?-i:[a-z])\w+)? (?:other |more )?((?-i:.*\b[a-z]{{3}}).*)$", re.I)  # "Two Faces" is somebody's name, and so is "The Five-Coloured Bird"
SOME = re.compile(r"^(?:[Tt]he |[Ss]ome |[Ss]everal |[Aa] few )?((?:(?!with\b|of\b|in\b|from\b|who\b|on\b|at\b|by\b)[\w'-]+ )*[a-z]+[a-rt-z]s(?: (?:with|of|in|from|who|on|at|by) .*)?)$")  # more than one of a kind, and nobody has said how many: then they are
FEW = 4
NAMED, ONE = re.compile(r"\b[A-Z]"), re.compile(r"^(?:the |an? )?(other |another |first |second )?", re.I)
SIDE = 6  # how many of a side are fought one by one; of more than that, only those who are near
PAGES = 6  # how many of their last fights somebody remembers
QUIET = re.compile(r"^Spent|already used this round|\bmark\b|\bmark\.|Unconscious|Prone|saving throws|\bchecks?\b|lost Dodge|no longer affects|is affected by|\bdied\.|\bresolved |spent \d+ |(?:gained|lost) (?:\d|[^.]{40})")  # what the board notes and nobody would tell; whether somebody who is down dies is settled afterwards
DEALT = re.compile(r"(\d+) (\w+) damage( to [^.(]+?)? \((?:\d+ taken by temporary HP; )?(\d+) HP left\)")
WOUNDS = ((0, "no harm"), (.2, "a light wound"), (.5, "a wound"), (1, "a bad wound"))  # by how much of what they had left it took
PLAIN = {"dropped and is dying": "goes down", "made the save": "withstood it", "failed the save": "could not withstand it", r"regained \d+ HP": "is mended a little", r"now has \d+ temporary HP": "is shielded",
         r"Damage reduced by \d+": "it hurts less", r" \d+ ft(?= by force)| \([^()]*\d[^()]*\)| with (?:Dis)?[Aa]dvantage": ""}  # numbers and rules of the board; whoever has them before them writes them down
WON = {True: -1, False: -2}  # what the beaten feel, after a bout and after blood
HATE = -3  # how somebody feels about the character who may well come to blows with them; as strong a liking makes them step in for somebody
STAND = 2  # how many of those who stand by are on the map; whoever has something at stake is nearest
SWORN = -6  # and from here on they kill them when they can
GAIN = {"rival": 150, "fight": 50, "mercy": 25}  # attainment points by the Bible, times the level


def law(scene, key="fight"):
    if place := vast.here(scene):
        return place["rooms"][scene.place["name"]].get(key.title())
    if scene.leads:
        on = scene.leads["data"]["errand"]
        site, part = on["is"], on["part"]
        if part and "rooms" in site:
            return site["rooms"][part - 1].get(key) or site.get(key)
        return site.get(key)


def may(scene, joining: bool = False) -> bool:
    """Can the character get into a fight at all, or step into the one that is about to start? A mortal has only the dice."""
    data = scene.actor["data"]
    return bool(scene.actor["body"]["level"]) and scene.actor["state"] == "" and not data.get("dying") and not helpless(scene) and "storm" not in data and (joining or "fight" not in scene.party["data"])


def near(scene) -> bool:
    """Can it come to blows here that the game fights out: with the player, or between two others?"""
    data = scene.actor["data"]
    return may(scene) or not (data.get("dying") or "storm" in data or data["trial"] == "climbing" or "fight" in scene.party["data"]) and sum(mind.level(one) > 0 for one in scene.people()) > 1


def watched(scene) -> dict | None:
    """The fight that is about to start here, if no player is in it."""
    now = scene.party["data"].get("fight")
    return now if now and not any(set(side) & set(scene.ids) for side in now["sides"]) else None


def others(scene) -> str:
    """Whoever of the companions has a fight before them now, and nothing if nobody does or it waits for them."""
    now = scene.party["data"].get("fight")
    return next((one["name"] for one in scene.living if one["id"] == now["who"] != scene.actor["id"]), "") if now and ("match" in now or not great.waits(scene)) else ""


def looks(scene, words: str, ask) -> tuple[str, str] | None:
    """Do the player's own words let two others fight it out, with or without a bet on one of them?"""
    if not (now := watched(scene)) or great.waits(scene) not in (None, scene.actor):  # a friend's bout waits for the friend
        return None
    if now["bout"] and (bet := bets.said(scene, [listed(fighters(scene, side)) for side in now["sides"]], words, ask)):
        return "fight", bet
    return ("fight", "") if ask(LOOKS, f"What they do: {words}\nAnswer:", 'root ::= "YES" | "NO"') == "YES" else None


def lays(scene, words: str, ask) -> str:
    """A friend has a bout before them, and the player's own words lay something on it. The bout waits all the same. Returns what the game master is told."""
    now = scene.party["data"].get("fight")
    if not now or not now["bout"] or great.waits(scene) in (None, scene.actor):
        return ""
    sides = [fighters(scene, side) for side in now["sides"]]
    names = [*map(listed, sides)]
    if not (bet := bets.said(scene, names, words, ask)):
        return ""
    side, stake = map(int, bet.split()[1:])
    now.setdefault("bets", {})[str(scene.actor["id"])] = bet = [side, min(stake, bets.purse(scene))]
    scene.marks.append({"type": "coin", "text": f"{scene.actor['name']} has {standing.says(scene, bet[1])} on {names[side]}"})
    return f"({scene.actor['name']} has {standing.says(scene, bet[1])} on {names[side]} now, and whoever holds the stakes here has written it down: it pays {bets.pays([[level(one) for one in each] for each in sides])[side]} for 1.)"


def strikes(scene, words: str, ask) -> str:
    """Do the player's own words start a fight, their own or one that they look on at? Returns what the game master is told if they do."""
    if not near(scene) or not (BLOWS.search(words) or arts.harms(scene.actor, words)):
        return ""
    # mortals and whoever is named but elsewhere as well, or a blow at one of them would be taken for one at the cultivator who is here
    away = scene.elsewhere(words)
    far = [one["name"] for one in away]
    seen = lambda one: f"{one['name']} ({beasts.on(scene, one)['look']})" if "beast" in one["data"] else one["name"]  # it is told as "the white back"
    question = lambda before: ASKED.format(there=", ".join([*(one["name"] for one in scene.living if one is not scene.actor), *map(seen, scene.in_view(words)), *far]) or "nobody", before=before, now=words)
    if ask(JUDGE, question(" ".join(scene.last.split()[-60:])), 'root ::= "BLOWS" | "NO"') == "NO":
        return ""
    who, whom, kind = ask(SIDES, question(scene.last), AGAINST).removeprefix("Answer: ").split(" | ")
    if hit := [one for one in away if re.search(rf"\b{re.escape(one['name'])}\b", f"{who}, {whom}")]:  # whoever is a match for them has to be found first: the passage stops before the first blow, and what it records begins the fight
        scene.hunts = any(map(level, hit))
        return ""
    able = [part for part in PARTS.split(who) + PARTS.split(whom) if (known := _mortal(scene, part)) and
            ask(ABLE, f"Land: {scene.land['name']}\nBefore: {' '.join(scene.last.split()[-60:])}\nWho: {known}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"]
    with scene.world.saving():
        return comes(scene, who, whom, kind, told=True, able=able)


def _mortal(scene, part: str) -> str:
    """Who these words mean and what is known of them, if nothing that is known makes them a cultivator."""
    if scene._who(part) or dead.called(scene, part):
        return ""
    one = scene.world.named(part, "person", near=scene.place["id"])
    return "" if mind.level(one or {"name": "", "about": f"{one_of(part)}, aged 20", "data": {}}) else f"{one['name']}, {one['about']}" if one else part


def fighters(scene, ids: list[int]) -> list[dict]:
    """The people of one side, the players' characters among them with their bodies."""
    return [next((one for one in scene.players if one["id"] == each), None) or scene.world.thing(each) for each in ids]


def comes(scene, who: str, whom: str, kind: str, told: bool = False, able=()) -> str:
    """It comes to blows between these two sides, by the words for them. Where a crowd comes at the character, it is a war.
    ``able`` are those who turn out to be cultivators only now that it matters."""
    sides = [PARTS.split(who), PARTS.split(whom)]
    mine = next((number for number, side in enumerate(sides) if any(scene._who(part) is scene.actor for part in side)), None)
    if kind != "bout" and mine is not None and may(scene) and (told := war.begins(scene, sides[mine], sides[1 - mine])):
        return told
    return begins(scene, [side(scene, parts, able, bool(number)) for number, parts in enumerate(sides)], kind, told)


def count(part: str) -> int:
    """How many people these words mean."""
    crowd = CROWD.match(part)
    return (int(crowd[1]) if crowd[1].isdigit() else COUNTS[crowd[1].lower()]) if crowd else FEW if SOME.match(part) else 1


def side(scene, parts: list[str], able=(), attacked: bool = False) -> list[dict]:
    """Whoever the game master has put on one side. Of a number of people without names, each becomes somebody. Another player's character is ``attacked`` like anybody else, but goes at nobody unless their own player says so."""
    out = []
    for part in parts:
        if crowd := CROWD.match(part):
            out += called_up(scene, many if (many := count(part)) <= SIDE else FEW, crowd[2], part in able)
        elif some := SOME.match(part):
            out += called_up(scene, FEW, some[1], part in able)
        elif played := scene._who(part):
            out += [played] * (attacked or played is scene.actor)
        elif key := dead.called(scene, part):
            here = next((one for one in scene.people() if one["data"].get("is") == key), None)
            out.append(here or dead.raise_one(scene.world, dead.court(scene), key, scene.place["id"]))
        elif not NAMED.search(what := part[(which := ONE.match(part)).end():]) and (which[1] or not scene.world.named(part, "person", near=scene.place["id"])):
            out += called_up(scene, 1, what, part in able)
        else:
            scene.on_person([], part)
            if (one := scene.world.named(part, "person", near=scene.place["id"])) and part in able:
                one["about"] = f"Cultivator. {one['about']}"
                scene.world.change(one["id"], about=one["about"])
            if one and "great" in one["data"].get("beast", {}) and one["place"] != scene.place["id"]:
                continue
            out.append(one)
    return list({one["id"]: one for one in out if one}.values())  # both halves of a name such as "The Distance Between Blade and Child" find the same one


def called_up(scene, count: int, what: str, able: bool) -> list[dict]:
    """So many new people of one kind, each with a name and a face. Several at once fight like one of many (``crowd``). Mortals are nobody's match on the board, and stay a crowd."""
    if key := dead.called(scene, what):
        court = dead.court(scene)
        return [dead.raise_one(scene.world, court, key, scene.place["id"], crowd=True) for _ in range(count)]
    what, out = one_of(what) + ", cultivator" * able, []
    host = powers.host(scene.land["key"], what, powers._here(scene), count > 1)
    for _ in range(count):
        age = mortal.chance.randrange(16, 30)
        if (level := mind.level({"name": "", "about": f"{what}, aged {age}", "data": {}})) or host:
            out.append(scene.stranger(what, level, age, host=host, **{"crowd": True} if count > 1 else {}))
    return out


def one_of(what: str) -> str:
    """Three "outer disciples" are each an outer disciple."""
    return re.sub(r"(?<=[a-z]{2}[a-rt-z])s\b", "", what, count=1)


def ready(scene, side: list[dict]) -> list[dict]:
    """Those who can fight, and whom it can be fought with. Whoever lies there beaten is no match for anybody."""
    return [each for each in side if level(each) and not each["state"] and not each["data"].get("dying") and each["id"] not in scene.party["data"].get("mercy", ())]


def level(one: dict) -> int:
    return one["body"]["level"] if "body" in one else mind.level(one)


def sprung(ours: list[dict], theirs: list[dict], known: list[dict]) -> dict:
    """An ambush. The one who leads it rolls once, against what each of the others takes in without looking out for it. A beast whose ways are ``known`` never sees it coming."""
    has = lambda one, skill: one["body"]["skills"].get(skill, mortal.mod(one["body"]["scores"][mortal.SKILLS[skill]])) if "body" in one else 2 + level(one) // 4
    rolled = mortal.chance.randint(1, 20) + has(ours[0], "Stealth")
    caught = [each for each in theirs if each in known or rolled >= 10 + has(each, "Perception")]
    return {"caught": [each["id"] for each in caught], "sprung": CAUGHT.format(caught=listed(caught), have="has" if len(caught) == 1 else "have") if caught else NOTICED.format(foe=listed(theirs))}


def torn(scene, now: dict) -> dict[str, list[int]]:
    """Who changes sides in a fight in earnest, to which one, and whose half of the hit points they wait for. Whoever stands by steps in for somebody they are fond of or, if there is nobody like that, against somebody they hate,
    and whoever fights beside somebody they hate turns on them, unless that one turns first. Nobody who stands a whole realm above the fight comes into it."""
    if "aside" not in now:
        return {}
    sides, out = [fighters(scene, ids) for ids in now["sides"]], {}
    top = mortal.realm(max(map(level, sum(sides, []))))
    for one in (each for each in (*sum(sides, []), *fighters(scene, now["aside"])) if each["kind"] == "person" and mortal.realm(level(each)) <= top):
        own = next((side for side in sides if one in side), None)
        felt = [(scene.world.bond(one["id"], each["id"]), number, each["id"]) for number, side in enumerate(sides) if own in (None, side) for each in side if each is not one and str(each["id"]) not in out]
        feels, number, whom = max(felt, key=lambda row: -row[0] if own else (row[0] >= -HATE, abs(row[0])), default=(0, 0, 0))
        if feels <= HATE or feels >= -HATE and not own:
            out[str(one["id"])] = [number if feels > 0 else 1 - number, whom]
    return out


def begins(scene, sides: list[list[dict]], kind: str, told: bool = False) -> str:
    """Blows are about to fall, and everybody is as strong as they are, whoever they fight, and as hurt as a fight earlier that day has left them. The same people do not go at each other twice in a day. Returns what the game master is told if the passage is still
    to come (``told``), and nothing if a mortal is in it: that is left to the dice. If a passage has ended with it, and the character has no chance, they have one move left to get away."""
    world, one, data = scene.world, scene.actor, scene.party["data"]
    rested = lambda each: world.now - each["data"].get("fought", world.now - DAY) >= DAY
    again = lambda each, others: not rested(each) and {other["id"] for other in others} <= set(each["data"].get("foes", ()))
    threat = data.get("threat") or {}
    if theirs := next((side for side in sides if threat.get("who") in [each["id"] for each in side]), None):  # whoever came along with them is in it too
        theirs += [world.thing(each) for each in threat.get("with", ()) if each not in [other["id"] for other in theirs]]
    if kind != "bout" and (met := data.get("prey")):
        for side in sides:
            ids = {each["id"] for each in side}
            if ids.intersection(met["guard"]):
                side.extend(world.thing(who) for who in met["guard"] if who not in ids)
    sides = [ready(scene, side)[:SIDE] for side in sides]
    if not all(sides):
        return ""
    if one not in sum(sides, []) and (played := next((each for each in sum(sides, []) if each["kind"] == "player"), None)):
        return begins(scene.beside(played["id"]), sides, kind, told)  # it is this one's fight, whoever's turn it is
    names = {"name": one["name"] if one in (*sides[0], *sides[1]) else listed(sides[0]), "foe": listed(sides[one not in sides[1]])}
    fresh = [[each for each in side if "body" in each or not again(each, others)] for side, others in zip(sides, sides[::-1])]
    if not all(fresh) or {each["id"] for each in fresh[0]} & {each["id"] for each in fresh[1]}:
        return SPENT.format(**names)
    ours = next((side for side in fresh if one in side), None)
    top = lambda side: mortal.realm(max(map(level, side)))
    hunt = any("great" in each["data"].get("beast", {}) for each in sum(fresh, []))
    if not hunt and top(fresh[0]) != top(fresh[1]) and not (ours and top(ours) == max(map(top, fresh))):
        if ours:
            foe = max(next(side for side in fresh if side is not ours), key=level)
            if told:
                one["data"]["hurt"] = one["body"]["hp"]
                return FELLED.format(**names, end=lost(scene, scene.marks, foe, kind == "bout"))
            if kind != "bout":
                data["threat"] = {"who": foe["id"], "now": True}
            return ""
        if top(fresh[0]) > top(fresh[1]):
            names = {"name": names["foe"], "foe": names["name"]}
        return FAR.format(**names)
    now = {"who": one["id"], "sides": [[each["id"] for each in side] for side in fresh], "bout": kind == "bout",
           "hurt": {str(each["id"]): each["data"]["stands"] for side in fresh for each in side if "stands" in each["data"] and not rested(each)}}
    if kind != "bout":
        now["aside"] = [each["id"] for each in ready(scene, scene.in_view()) if each["id"] not in sum(now["sides"], []) and "beast" not in each["data"] and rested(each)]
        wants = torn(scene, now)
        now["aside"] = sorted(now["aside"], key=lambda each: str(each) not in wants)[:STAND]
    for each in (each for side in (*fresh, fighters(scene, now.get("aside", ()))) for each in side if "body" not in each):
        each["data"]["level"] = level(each)
        world.change(each["id"], data=each["data"])
    if theirs:
        del data["threat"]
    known = beasts.unawares(scene, fresh[1])
    data["fight"] = now | (sprung(*fresh, known) if known or kind == "ambush" else {})
    return (great.call(scene) if kind == "bout" else "") + BEGUN.format(**names, sprung=data["fight"].get("sprung", ""), new="" if ours else "".join(f" {each['name']}: {each['about'].rstrip('.')}." for side in fresh for each in side))


def joins(scene, number: int) -> None:
    """The player steps in, on one of the two sides. A war has them from then on, push after push."""
    now, lead = scene.party["data"]["fight"], great.waits(scene)
    if lead:
        war.joins(scene, lead)
    else:
        now["sides"][number].insert(0, scene.actor["id"])


def _wound(found: re.Match) -> str:
    dealt, kind, whom, left = int(found[1]), found[2], found[3] or "", int(found[4])
    return f"{next(words for most, words in WOUNDS if dealt <= most * (dealt + left))}{whom} ({kind})"


def _plain(text: str) -> str:
    text = DEALT.sub(_wound, text)
    for board, plain in PLAIN.items():
        text = re.sub(board, plain, text)
    return text


def story(events: list[dict]) -> str:
    """The board's own log, turn by turn, without what only a board needs."""
    rounds: list[list[str]] = []
    for event in events:
        brief = event.get("brief") or {}
        text = _plain(brief.get("text") or "")
        if event["event_type"] == "ROUND_STARTED":
            rounds.append([f"ROUND {len(rounds) + 1}"])
        elif not rounds or QUIET.search(text):
            continue
        elif brief.get("kind") == "turn":
            rounds[-1].append((whose := text.partition(" · ")[2].removesuffix("'s turn")) + ":")
        elif brief.get("kind") == "head":
            rounds[-1].append(f"  {_plain(brief['ability']).removeprefix('Willing Creature + ')}" + (f" at {brief['targets']}" if brief["targets"] else "") + ".")
        elif brief.get("kind") == "clause" and len(rounds[-1]) > 1:
            rounds[-1][-1] += " " + text.removeprefix(whose + " ")
    told = [re.sub(r"(?: moved \d+ ft\.)+", " moved.", "\n".join(lines)) for lines in rounds]
    told = [re.sub(r"\n[^\n ][^\n]*:(?:(?: moved\.)? gained Dodge\.)?(?=\n[^ ]|$)", "", lines) for lines in told]  # whoever is down, only waits, or stands by and keeps out of the way
    told = [re.sub(r" gained ([^.\n]+)\.([^\n]*) lost \1\.", r"\2", lines) for lines in told]
    if len(told) <= MIDDLE:
        return "\n".join(told)
    fell = "".join(f" {who} went down there." for who in re.findall(r"([^.\n]+) goes down\.", "\n".join(told[2:-3])))
    return "\n".join([*told[:2], f"(ROUNDS 3 TO {len(told) - 3} went back and forth in the same way.{fell})", *told[-3:]])


def after(scene, marks: list[dict], now: dict, fought: dict, ask) -> str:
    """What the fight leaves behind, for everybody in it. Returns what the game master is told."""
    one, world, place, name, bout, left = scene.actor, scene.world, scene.place, scene.actor["name"], now["bout"], fought["each"]
    began, aside, turns, things, cored = [fighters(scene, ids) for ids in now["sides"]], fighters(scene, now.get("aside", ())), torn(scene, now), [], ""
    met = [*sum(began, []), *aside]
    sides = [[each for each in met if left[each["id"]]["on"] == number] for number in (0, 1)]  # as they stood at the end
    turned = ""
    for each in met:
        to, whom = turns.get(str(each["id"]), (None, 0))
        if to is not None and left[each["id"]]["on"] == to:
            felt = world.one("SELECT score,why FROM bond WHERE person=? AND toward=?", each["id"], whom)
            turned += (CAME if each in aside else TURNED).format(who=each["name"], whom=world.thing(whom)["name"], way="to help" if felt["score"] > 0 else "against", why=felt["why"])
    everybody = [*sides[0], *sides[1]]
    players = [each for each in everybody if each["kind"] == "player"]
    for each in everybody:
        each["data"]["pages"] = [*each["data"].get("pages", []), {**left[each["id"]]["page"], "bout": bout}][-PAGES:]
        things += treasures.among(scene.items(each["id"]))
        gone = treasures.fought(scene, each, left[each["id"]]["pieces"])
        before = mortal.uses(each, world.now)
        each["data"]["used_up"] = {pool: before[pool] if pool in before and before[pool][0] <= use[0] else [*use, world.now] for pool, use in left[each["id"]]["uses"].items()}
        if each in players:
            each["data"].update(hurt=each["body"]["hp"] - left[each["id"]]["hp"], spent={pool: most - left[each["id"]]["left"][pool] for pool, most in each["body"]["pools"].items()})
            if left[each["id"]]["dice"] is not None:
                each["data"]["dice"] = each["body"]["level"] - left[each["id"]]["dice"]
            marks += gone
        else:
            foes = [other["id"] for other in everybody if left[other["id"]]["on"] != left[each["id"]]["on"]]
            today = each["data"].get("foes", []) if world.now - each["data"].get("fought", -DAY) < DAY else []
            each["body"] = world.bodies.of(each)
            each["data"].update(fought=world.now, foes=sorted({*today, *foes}), stands=max(1, left[each["id"]]["hp"]))
            world.change(each["id"], data=each["data"])
    at_war = "war" in one["data"]
    here, what, won = [*scene.ids, *(each["id"] for each in (*scene.people(), *everybody))], "a bout" if bout else "a fight", fought["won"]
    winners, beaten = sides if won != 1 else sides[::-1]
    result = f"{listed(winners)} " + (f"beat {listed(beaten)}" if won is not None else f"and {listed(beaten)} fought and neither could beat the other")
    world.happened(f"{result} in {what} at {place['name']}.", place=place["id"], region=scene.party["region"], reach="town", about=here)
    marks.append({"type": "" if one not in everybody else "got" if won is not None and one in winners else "gone", "text": f"{result} in {fought['rounds']} round{'s' * (fought['rounds'] != 1)}"})
    down = [each for each in players if won is not None and each in beaten and (not bout or left[each["id"]]["hp"] <= 0)]
    for each in players:
        if each not in down and left[each["id"]]["hp"] <= 0:
            mortal.heal(each, 1)  # the others have seen to them
    if won is None:
        end = DRAWN if any(left[each["id"]]["hp"] > 0 for each in everybody) else FELL
    else:
        winner = max(winners, key=lambda each: left[each["id"]]["hp"])
        risen = left[winner["id"]]["hp"] <= 0  # a beast or a summoned thing can win after whoever brought it has fallen
        ours = [each for each in players if each in winners]
        count = [each for each in beaten if each not in players or world.now - each["data"].get("fought", -DAY) >= DAY]  # from the same friend one learns something once a day
        for each in count:
            each["data"]["fought"] = world.now
        for each in ours:
            for foe in beaten:
                if side := foe["data"].get("side_of"):
                    world.feels(side, each["id"], -2, "beat one of their guards")
                    each["data"].setdefault("passed", {})[str(place["id"])] = side
            rival = min(world.bond(foe["id"], each["id"]) for foe in beaten) <= HATE
            marks += standing.gain(each, GAIN["rival" if rival else "fight"] * sum(map(level, count)) // len(winners))
            marks += insight.beaten(each, sum(map(level, count)) // len(winners), f"{listed(beaten)} at {place['name']}")
        ends = [ALONE.format(winner=winner["name"])] * risen
        if bout:
            ends.append(f"{result}. Everybody lives. {fought.get('reason', '')}")
        spares = not bout and ours  # another player says what becomes of those who are down
        if down and not ours and scene.leads:
            scene.leads["data"]["errand"]["failed"] += 1
        for each in sorted(down, key=lambda each: each is one) if not spares else ():  # it is settled with each of them in turn, as if the turn were theirs
            scene.actor = each
            ends.append(lost(scene, marks, winner, bout))
            if came := cores.saved(scene, marks, f"{fought['story']}\n{ends[-1]}", ask):
                ends.append(came)
                cored = cores.TELLS.format(name=each["name"])
            if scene.fell == "dead":
                scene.dies(each, scene.cause)
        scene.actor, scene.fell = one, scene.fell if one in down and not spares else ""
        others = [each for each in beaten if each not in players and left[each["id"]]["hp"] <= 0]
        for each in others:
            if not bout:
                purse.beaten(scene, each)
                each["data"]["lies"] = world.now + DAY
                world.change(each["id"], data=each["data"])
            world.feels(each["id"], winner["id"], WON[bout], f"was beaten by them in {what}")
        if bout and others:
            ends.append(OVER.format(beaten=listed(others), are="is" if len(others) == 1 else "are"))
        elif spares and (others or down):
            fallen = [each for each in beaten if each in others or each in down]
            victor = one if one in ours else ours[0]
            scene.party["data"].update(mercy=[each["id"] for each in fallen], victor=victor["id"])
            ends.append(MERCY.format(beaten=listed(fallen), are="is" if len(fallen) == 1 else "are", name=victor["name"], when=", and until then they lie there" if at_war else ": stop before that"))
        elif not bout:
            ends += [_fate(scene, each, winner) for each in others]
        if hurt := [each for each in winners if each not in (one, winner) and left[each["id"]]["hp"] <= 0]:
            ends.append(HURT.format(hurt=listed(hurt), are="is" if len(hurt) == 1 else "are", winner=winner["name"]))
        end = " ".join(ends)
    beside, also = fought.get("beside", ()), ""
    if "ring" in scene.party["data"]:
        won = great.ahead(sides, fought)
        more, also = great.fought(scene, marks, sides[won][0], sides[1 - won][0], fought)
        end += more
    journal.saw(scene, marks, everybody, fought["story"])
    used = {art["name"]: arts.does(art) for art in (*(art for each in everybody for art in (*arts.known(each), *arts.form(each))), *things)}
    if not bout and won is not None and (met := scene.party["data"].get("prey")) and any(each["id"] in met["guard"] for each in beaten) and (robber := next((each for each in winners if each in players), None)):
        end += cargo.robbed(scene.beside(robber["id"]), marks, "ALL")
    if "crew" in now and won is not None:
        end += bands.won(scene, marks, now["crew"], winners[0])
    if "hall" in now:
        end += halls.fought(scene, marks, won is not None and one in winners)
    if one["data"].pop("seat", None):
        end += veins.settle(scene, veins.here(scene), won is not None and one in winners)
    if caved := "cave" in one["data"]:
        end += caves.fought(scene, marks, next(each for each in (*winners, *beaten) if each is not one), won is not None and one in winners)
    if asked := "door" in one["data"]:
        end += doors.fought(scene, marks, next(each for each in (*winners, *beaten) if each is not one), won is not None and one in winners)
    if at_war:
        end += war.fought(scene, marks, [fought, *beside])
    for whose, bet in now.get("bets", {}).items():
        end += bets.settle(scene.beside(int(whose)), marks, bet, sides, [[level(each) for each in side] for side in sides], won)
    in_it, many = one in everybody, len(everybody) > 2
    scene.tells = ORDER.format(name=name, words="290 to 400" if at_war else "260 to 360" if many or beside or "hall" in now or caved or asked else "180 to 250", saw="went through it" if in_it else "saw it from where they stand", part="" if in_it else ", and takes no part in it") + MANY.format(name=name) * many + SWAYED.format(turned=turned) * bool(turned) + also + cored
    return TOLD.format(ours=listed(began[0]), foes=listed(began[1]), by="" if in_it else BY.format(name=name), sprung=now.get("sprung", "") + turned, story=fought["story"], end="How it ended: " + end,
                       used=" ".join(f"{art}: {about}" for art, about in used.items() if art in fought["story"]) or "none but their hands and weapons.")


def wills(scene, foe: dict) -> int:
    """What somebody does with the character when words are over, by their own mind. Whoever hates them so much kills them."""
    one = scene.actor
    score = scene.world.bond(foe["id"], one["id"])
    if score <= SWORN:
        return 0
    return mind.toward(scene, foe)


def _fate(scene, one: dict, winner: dict) -> str:
    """Two others have fought in earnest, and whoever won does with the beaten one what they are like."""
    world, name, them = scene.world, one["name"], winner["name"]
    did = mind.does(winner, "weaker", world.bond(winner["id"], one["id"]))
    if did == 0 and not days.needed(world, scene.land, one):
        world.happened(f"{them} killed {name} at {scene.place['name']}.", place=scene.place["id"], region=scene.party["region"], reach="town", about=[*scene.ids, *(each["id"] for each in scene.people())])
        scene.on_gone([], name, f"killed by {them}")
        return f"{them} does not stop when {name} is down, and kills them. Write how."
    if did == 2 and (things := treasures.among(scene.items(one["id"]))):
        world.change(things[0]["id"], f"{them} took it off {name}", holder=winner["id"])
        return f"{name} is down and bleeding, and lives. {them} takes {treasures.the(things[0]['name'])} off them and keeps it."
    if did == 1:
        return f"{name} is down, and {them} kneels, stops the bleeding and lets them live. Show why somebody like {them} would."
    return f"{name} is down and bleeding, and lives. {them} looks at them once and walks away."


def lost(scene, marks: list[dict], foe: dict, bout: bool) -> str:
    """The player is down. After a bout they get up again; otherwise whoever beat them does with them what they are like."""
    one, them, name = scene.actor, foe["name"], scene.actor["name"]
    scene.party["data"].pop("threat", None)  # this was it
    if bout:
        mortal.heal(one, 0)
        one["data"]["hurt"], scene.fell = one["body"]["hp"] - 1, ""
        return f"{name} is down and the bout is over. They come to a few breaths later, hardly able to stand, and everybody has seen it."
    if foe["kind"] == "player":  # who says it for themselves
        one["data"]["hurt"], scene.party["data"]["mercy"] = one["body"]["hp"], [one["id"]]
        return MERCY.format(beaten=name, are="is", name=them, when=": stop before that")
    one["data"]["dying"], scene.fell = {"good": 0, "bad": 0}, "dying"
    insight.dying(one, scene.place["name"])
    did = wills(scene, foe)
    if did == 0:
        del one["data"]["dying"]
        scene.fell, scene.cause = "dead", f"killed by {them}"
        return f"{them} does not stop when {name} is down, and kills them. Write how, and who is left standing."
    if did == 1:
        mortal.heal(one, 1)
        scene.fell = ""
        return f"{name} is down, and {them} kneels, stops the bleeding and leaves them alive, hardly able to stand. Show why somebody like {them} would."
    if did == 2 and (coin := one["data"]["coin"]):
        scene.on_coin(marks, name, f"-{coin} CC", f"for what {them} took off them")
        return f"{name} is down and dying. {them} finds the purse in their clothes, with everything {name} had, and is gone with it. The rest of what they carry stays on them."
    return f"{name} is down and dying. {them} looks at them once and walks away."


def helpless(scene) -> bool:
    """Whether the character lies there beaten by another player's, who has not said yet what becomes of them."""
    return scene.actor["id"] in scene.party["data"].get("mercy", ())


def lie(scene) -> str:
    """What the game master is told while somebody lies there whom the party has beaten."""
    if helpless(scene):
        return HELPLESS.format(name=scene.actor["name"])
    beaten = [one for one in map(scene.world.thing, scene.party["data"].get("mercy", ())) if not one["state"]]
    return LIES.format(beaten=listed(beaten), are="is" if len(beaten) == 1 else "are", name=scene.actor["name"]) if beaten else ""


def slain(scene, beaten: list[int], called: list[list[str]], passage: str, ask) -> list[list[str]]:
    """The records for those who lay at the character's mercy and die in this ``passage``, if the game master has ``called`` none. ``ask`` puts the question by itself."""
    if scene.actor["id"] in beaten:
        return []
    gone = " ".join(row[1] for row in called if row[0] == "GONE")
    return [["GONE", one["name"], f"killed by {scene.actor['name']}"] for one in map(scene.world.thing, beaten)
            if not one["state"] and one["name"] not in gone and ask(KILLED, f"Who: {one['name']}\nPassage: {passage}\nAnswer:", 'root ::= "YES" | "NO"') == "YES"]


def spared(scene, beaten: list[int]) -> list[dict]:
    """Somebody lay at the character's mercy, and a passage later they are still alive. Another player's character is on their feet again."""
    alive, marks = [foe for foe in fighters(scene, beaten) if not foe["state"]], []
    victor, = fighters(scene, [scene.party["data"].pop("victor", scene.actor["id"])])
    for foe in alive:
        if foe["kind"] == "player":
            mortal.heal(foe, 1)
            marks.append({"type": "heal", "text": f"{foe['name']} is on their feet again: {mortal.hp(foe)} of {foe['body']['hp']} HP"})
        elif victor["id"] not in beaten:
            scene.world.feels(foe["id"], victor["id"], 3, "let them live when they lay beaten")
            marks += standing.gain(victor, GAIN["mercy"] * foe["data"]["level"])
    return marks


def _hands(scene, now: dict) -> list[dict]:
    """Which players' characters in a fight on the board are still played by hand."""
    actor, hands = scene.world.bodies.actor, scene.world.bodies.by_hand(now["match"])
    return [one for one in scene.players if one["id"] in sum(now["sides"], []) and actor(one) in hands]


def lets(scene) -> list[dict]:
    """Whom the game is to play from now on: the character themselves, or, if it does that already, whoever is left."""
    hands = _hands(scene, scene.party["data"]["fight"])
    return [scene.actor] if scene.actor in hands else hands


def view(scene) -> dict | None:
    """What the page shows while a fight is open."""
    now = scene.party["data"].get("fight")
    if not now:
        return None
    waits = "" if (whose := great.waits(scene)) in (None, scene.actor) else whose["name"]  # the friend who is to begin it
    sides, match = [fighters(scene, ids) for ids in now["sides"]], now.get("match")
    mine, others = next((number for number, side in enumerate(sides) if scene.actor in side), None), [one for one in scene.players if one is not scene.actor]
    beside = [one for one in sides[mine] if one is not scene.actor] if mine is not None else []
    shown = [", ".join(f"{one['name']}, level {level(one)}" for one in side) for side in sides]
    over = bool(match) and scene.world.bodies.over(match)
    hands = _hands(scene, now) if match and not over else []
    return {"sign": law(scene, "sign") or "", "call": great.call(scene) if now["bout"] else "", "sides": shown, "names": [listed(side) for side in sides], "mine": mine, "friend": next((number for number, side in enumerate(sides) if any(one in side for one in others)), None),
            "beside": listed(beside) if beside else "", "aside": f"{listed(aside)} {'stand' if aside[1:] else 'stands'} by." if (aside := fighters(scene, now.get("aside", ()))) else "", "bout": now["bout"], "sprung": now.get("sprung", ""),
            "bet": bets.view(scene, now, [[level(one) for one in side] for side in sides]) if waits or watched(scene) else None, "waits": waits, "laid": now.get("bets", {}).get(str(scene.actor["id"])), "joins": [] if mine is not None or now["bout"] or match or not may(scene, True) else [0, 1] if not waits else [0] * ("war" in whose["data"]), "match": match, "actor": match and scene.world.bodies.actor(scene.actor), "over": over,
            "given": bool(match) and not over and mine is not None and scene.actor not in hands, "hands": listed(friends) if (friends := [one for one in hands if one is not scene.actor]) else ""}
