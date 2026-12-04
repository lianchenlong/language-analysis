-- Test-only subset of pinned ECDICT / CMUdict. See README.md.
CREATE TABLE entries(word TEXT PRIMARY KEY COLLATE NOCASE, phonetic TEXT, definition TEXT, translation TEXT, pos TEXT, exchange TEXT);
CREATE TABLE variants(form TEXT COLLATE NOCASE, lemma TEXT COLLATE NOCASE);
CREATE TABLE pronunciations(word TEXT PRIMARY KEY COLLATE NOCASE, variants TEXT);
INSERT INTO entries VALUES('a','ei','n. the 1st letter of the Roman alphabet
n. the blood group whose red cells carry the A antigen','第一个字母 A; 一个; 第一的\r
art. [计] 累加器, 加法器, 地址, 振幅, 模拟, 区域, 面积, 汇编, 组件, 异步','','');
INSERT INTO entries VALUES('adult','''ædʌlt','n. a fully developed person from maturity onward
n. any mature animal
s. (of animals) fully developed','n. 成人, 成虫
a. 成年的, 成熟的','','s:adults');
INSERT INTO entries VALUES('and','ænd','conj. A particle which expresses the relation of connection or
   addition. It is used to conjoin a word with a word, a clause with a
   clause, or a sentence with a sentence.
conj. In order to; -- used instead of the infinitival to,
   especially after try, come, go.
conj. It is sometimes, in old songs, a mere expletive.
conj. If; though. See An, conj.','conj. 和, 与
[计] 与','','');
INSERT INTO entries VALUES('are','ɑ:','n. a unit of surface area equal to 100 square meters','be的现在时复数或第二人称单数','','s:ares');
INSERT INTO entries VALUES('babies','','n a very young child (birth to 1 year) who has not yet begun to walk or talk
n the youngest member of a group (not necessarily young)
n an immature childish person
n an unborn child; a human fetus
n (slang) sometimes used as a term of address for attractive young women
n a very young mammal
n a project of personal concern to someone
v treat with excessive indulgence','n. 婴儿（baby的复数）','','1:s3/0:baby');
INSERT INTO entries VALUES('building','''bildiŋ','n. a structure that has a roof and walls and stands more or less permanently in one place
n. the occupants of a building','n. 建筑物, 建筑
[法] 营造, 建筑, 建筑物','','0:build/1:i/s:buildings/i:building');
INSERT INTO entries VALUES('carefully','''kєәfuli','r. taking care or paying attention','adv. 小心地, 谨慎地','','');
INSERT INTO entries VALUES('cat','kæt','n. feline mammal usually having thick soft fur and no ability to roar: domestic cats; wildcats
n. a spiteful woman gossip
v. beat with a cat-o''-nine-tails','n. 猫, 恶妇
vi. 呕吐
计算机辅助教育, 计算机辅助测试, 计算机辅助翻译, 计算机辅助排版
[计] 计算机辅助教学, 计算机辅助翻译, 计算机辅助排字, 计算机辅助测试','','s:cats/i:catting/p:catted/3:cats/d:catted');
INSERT INTO entries VALUES('children','''tʃildrәn','n a young person of either sex
n a human offspring (son or daughter) of any age
n an immature childish person
n a member of a clan or tribe','pl. 孩子, 孩子们','','0:child/1:s/s:childrens');
INSERT INTO entries VALUES('classical','''klæsikl','a. of or relating to the most highly developed stage of an earlier civilisation and its culture
a. of or relating to the study of the literary works of ancient Greece and Rome
s. (language) having the form used by ancient standard authors
s. of or pertaining to or characteristic of the ancient Greek and Roman cultures','a. 古典的, 正统派的, 经典的
[医] 古典的; 标准的, 典型的','','s:classicals');
INSERT INTO entries VALUES('clear','kliә','n. the state of being free of suspicion
v. make a way or path by removing objects
v. remove
v. be debited and credited to the proper bank accounts','a. 清楚的, 明确的, 澄清的
adv. 清晰地
vt. 澄清, 清除障碍
vi. 放晴, 变清澈
n. 空隙
[计] 清除','','d:cleared/r:clearer/p:cleared/i:clearing/t:clearest/3:clears');
INSERT INTO entries VALUES('daily','''deili','n. a newspaper that is published every day
s. of or belonging to or occurring every day
r. every day; without missing a day','a. 每日的, 日常的
adv. 每日地, 日常地
n. 日报','','s:dailies');
INSERT INTO entries VALUES('developing','di''velәpiŋ','s. relating to societies in which capital needed to industrialize is in short supply','a. 发展中的
[计] 显影','','0:develop/1:i/i:developing');
INSERT INTO entries VALUES('each','i:tʃ','s. (used of count nouns) every one considered individually
r. to or from every one of two or more (considered individually)','a. 每个, 每一
adv. 每个
pron. 每个, 个人, 各自','','');
INSERT INTO entries VALUES('early','''ә:li','a. at or near the beginning of a period of time or course of events or before the usual or expected time
a. being or occurring at an early stage of development
s. belonging to the distant past
s. very young','a. 早的, 早熟的
adv. 很早, 初','','r:earlier/t:earliest');
INSERT INTO entries VALUES('enjoy','in''dʒɒi','v. derive or receive pleasure from; get enjoyment from; take pleasure in
v. have benefit from
v. have for one''s benefit','vt. 享受, 喜欢, 欣赏
[法] 享受, 享有, 获得某种利益','','p:enjoyed/i:enjoying/d:enjoyed/3:enjoys');
INSERT INTO entries VALUES('family','''fæmәli','n. a social unit living together
n. primary social group; parents and children
n. people descended from a common ancestor
n. (biology) a taxonomic group containing one or more genera','n. 家庭, 家人, 族
a. 家庭的','','s:families');
INSERT INTO entries VALUES('hello','hә''lәu','n. an expression of greeting','interj. 喂, 嘿','','s:hellos');
INSERT INTO entries VALUES('i','ai','n. the 9th letter of the Roman alphabet','pron. 我
[计] 电流, 中断, 指令, 指示符','','');
INSERT INTO entries VALUES('learn','lә:n','v. gain knowledge or skills
v. get to know or become aware of, usually accidentally
v. be a student of a certain subject','vt. 学习；认识到；得知','','d:learned/i:learning/p:learned/3:learns');
INSERT INTO entries VALUES('listen','''lisn','v. hear with intention
v. listen and pay attention','vi. 听, 倾听, 听从
n. 听, 倾听','','p:listened/i:listening/d:listened/3:listens');
INSERT INTO entries VALUES('music','''mju:zik','n. an artistic form of auditory communication incorporating instrumental or vocal tones in a structured and continuous manner
n. any agreeable (pleasing and harmonious) sounds
n. musical activity (singing or whistling etc.)
n. (music) the sounds produced by singers or musical instruments (or reproductions of such sounds)','n. 音乐, 乐曲','','s:musics');
INSERT INTO entries VALUES('my','mai','a. Of or belonging to me; -- used always attributively; as, my
   body; my book; -- mine is used in the predicate; as, the book is mine.
   See Mine.','pron. 我的
[医] 迈尔(热容单位)','','');
INSERT INTO entries VALUES('native','''neitiv','n. an indigenous person who was born in a particular place
n. a person born in a particular place or country
n. indigenous plants and animals
a. characteristic of or existing by virtue of geographic origin','n. 本地人, 土产, 当地人
a. 本国的, 与生俱来的, 自然的','','s:natives');
INSERT INTO entries VALUES('natural','''nætʃәrәl','n. someone regarded as certain to succeed
n. a notation cancelling a previous sharp or flat
n. (craps) a first roll of 7 or 11 that immediately wins the stake
a. in accordance with nature; relating to or concerning nature','n. 白痴
a. 自然的, 自然界的, 本能的, 天然的, 物质的, 正常的, 原始的, 自然数的','','');
INSERT INTO entries VALUES('new','nju:','a. not of long duration; having just (or relatively recently) come into being or been made or acquired or discovered
s. having no previous example or precedent or parallel
s. other than the former one(s); different
a. unaffected by use or exposure','a. 新的, 陌生的, 最近的, 不熟悉的
[法] 新发现的, 新的, 重新开始的','','r:newer/t:newest');
INSERT INTO entries VALUES('now','nau','n. the momentary present
r. in the historical present; at this point in the narration of a series of past events
r. used to preface a command or reproof or request
r. at the present moment','adv. 现在, 刚才, 目前
n. 现在
a. 现在的
conj. 由于','','');
INSERT INTO entries VALUES('patient','''peiʃәnt','n. a person who requires medical care
a. enduring trying circumstances with even temper or characterized by such endurance','n. 病人, 承受者
a. 忍耐的, 容忍的, 有耐性的, 坚忍的','','s:patients');
INSERT INTO entries VALUES('phrase','freiz','n. an expression consisting of one or more words forming a grammatical constituent of a sentence
n. a short musical passage
n. dance movements that are linked in a single choreographic sequence
v. divide, combine, or mark into phrases','n. 惯用语, 词组, 成语, 措词, 乐句
vt. 用短语表达, 把(乐曲)分成短句
[计] 短语','','s:phrases/d:phrased/p:phrased/i:phrasing/3:phrases');
INSERT INTO entries VALUES('practice','''præktis','n. a customary way of operation or behavior
n. translating an idea into action
n. the exercise of a profession
n. knowledge of how something is usually done','n. 实践, 练习, 实行, 惯例, 习惯, 开业
v. 实践, 实行, 练习, 实习, 业务','','s:practices/3:practices/i:practicing/p:practiced/d:practiced');
INSERT INTO entries VALUES('pregnant','''pregnәnt','a. carrying developing offspring within the body or being about to produce new life','a. 怀孕的, 充满的, 思想丰富的, 成果丰硕的
[医] 妊娠的, 有孕的','','');
INSERT INTO entries VALUES('record','ri''kɒ:d','n. anything (such as a document or a phonograph record or a photograph) providing permanent evidence of or information about past events
n. the number of wins versus losses and ties a team has had
n. the sum of recognized accomplishments
n. a compilation of the known facts regarding something or someone','n. 记录, 履历, 档案, 审判记录, 最高纪录, 唱片
vt. 记录, 记载, 标明, 将...录音
vi. 记录, 录音, 可被录音
a. 创纪录的
[计] 录制, 记录','','s:records/d:recorded/p:recorded/i:recording/3:records');
INSERT INTO entries VALUES('repeat','ri''pi:t','n. an event that repeats
v. to say, state, or perform again
v. to say again or imitate
v. do over','n. 重复, 反复
vt. 重做, 重复, 复述, 使再现, 复制
vi. 重复
[计] 重复','','p:repeated/d:repeated/i:repeating/3:repeats/s:repeats');
INSERT INTO entries VALUES('rhythm','''riðәm','n. the basic rhythmic unit in a piece of music
n. recurring at regular intervals
n. the arrangement of spoken words alternating stressed and unstressed elements','n. 旋律, 节奏, 韵律, 匀称, 张弛节律
[医] 节律','','s:rhythms');
INSERT INTO entries VALUES('short','ʃɒ:t','n. the location on a baseball field where the shortstop is stationed
a. primarily temporal sense; indicating or being or seeming to be limited in duration
a. (primarily spatial sense) having little length or lacking in length
a. low in stature; not tall','a. 短的, 近的, 矮的, 短期的, 简短的, 少量的
adv. 简短地, 突然
n. 扼要, 短片, 缺乏
vt. 故意少给, 使短路','','r:shorter/t:shortest/i:shorting/p:shorted/3:shorts/d:shorted');
INSERT INTO entries VALUES('speech','spi:tʃ','n. (language) communication by word of mouth
n. something spoken
n. the exchange of spoken words','n. 演讲, 说话, 谈话, 言语, 引语, 民族语言
[医] 言语, 语言','','s:speeches');
INSERT INTO entries VALUES('the','ðә','v. i. See Thee.
definite article. A word placed before nouns to limit or
   individualize their meaning.
adv. By that; by how much; by so much; on that account; -- used
   before comparatives; as, the longer we continue in sin, the more
   difficult it is to reform.','art. 那','','');
INSERT INTO entries VALUES('then','ðen','n. that time; that moment
s. at a specific prior time
r. subsequently or soon afterward (often used as sentence connectors)
r. in that case or as a consequence','adv. 然后, 当时
conj. 然后, 当时
n. 那时','','');
INSERT INTO entries VALUES('they','ðei','obj. The plural of he, she, or it. They is never used
   adjectively, but always as a pronoun proper, and sometimes refers to
   persons without an antecedent expressed.','pron. 他们, 它们','','');
INSERT INTO entries VALUES('through','θru:','s. (of a route or journey etc.) continuing without requiring stops or changes
r. from beginning to end
r. over the whole distance
r. to completion','adv. 穿越, 从头至尾, 到底, 因为
prep. 经过, 穿过
a. 对穿的, 直达的, 完结的','','');
INSERT INTO entries VALUES('to','tu:','prep. The preposition to primarily indicates approach and arrival,
   motion made in the direction of a place or thing and attaining it,
   access; and also, motion or tendency without arrival; movement toward;
   -- opposed to from.
prep. Hence, it indicates motion, course, or tendency toward a
   time, a state or condition, an aim, or anything capable of being
   regarded as a limit to a tendency, movement, or action; as, he is going
   to a trade; he is rising to wealth and honor.
prep. In a very general way, and with innumerable varieties of
   application, to connects transitive verbs with their remoter or
   indirect object, and adjectives, nouns, and neuter or passive verbs
   with a following noun which limits their action. Its sphere verges upon
   that of for, but it contains less the idea of design or appropriation;
   as, these remarks were addressed to a large audience; let us keep this
   seat to ourselves; a substance sweet to the taste; an event painful to
   the mind; duty to God and to our parents; a dislike to spirituous
   liquor.
prep. As sign of the infinitive, to had originally the use of last
   defined, governing the infinitive as a verbal noun, and connecting it
   as indirect object with a preceding verb or adjective; thus, ready to
   go, i.e., ready unto going; good to eat, i.e., good for eating; I do my
   utmost to lead my life pleasantly. But it has come to be the almost
   constant prefix to the infinitive, even in situations where it has no
   prepositional meaning, as where the infinitive is direct object or
   subject; thus, I love to learn, i.e., I love learning; to die for one''s
   country is noble, i.e., the dying for one''s country. Where the
   infinitive denotes the design or purpose, good usage formerly allowed
   the prefixing of for to the to; as, what went ye out for see? (Matt.
   xi. 8).
prep. In many phrases, and in connection with many other words, to
   has a pregnant meaning, or is used elliptically.
prep. Extent; limit; degree of comprehension; inclusion as far as;
   as, they met us to the number of three hundred.
prep. Effect; end; consequence; as, the prince was flattered to
   his ruin; he engaged in a war to his cost; violent factions exist to
   the prejudice of the state.
prep. Apposition; connection; antithesis; opposition; as, they
   engaged hand to hand.
prep. Accord; adaptation; as, an occupation to his taste; she has
   a husband to her mind.
prep. Comparison; as, three is to nine as nine is to twenty-seven;
   it is ten to one that you will offend him.
prep. Addition; union; accumulation.
prep. Accompaniment; as, she sang to his guitar; they danced to
   the music of a piano.
prep. Character; condition of being; purpose subserved or office
   filled.','prep. 到, 向, 趋于
adv. 向前','','');
INSERT INTO entries VALUES('together','tә''geðә','s. mentally and emotionally stable
r. in contact with each other or in proximity
r. assembled in one place
r. in each other''s company','adv. 一起, 共同, 彼此','','');
INSERT INTO entries VALUES('we','wi:','pl.  of I
obj. The plural nominative case of the pronoun of the first
   person; the word with which a person in speaking or writing denotes a
   number or company of which he is one, as the subject of an action
   expressed by a verb.','pron. 我们','','');
INSERT INTO entries VALUES('with','wið','n. See Withe.
prep. With denotes or expresses some situation or relation of
   nearness, proximity, association, connection, or the like.
prep. To denote a close or direct relation of opposition or
   hostility; -- equivalent to against.
prep. To denote association in respect of situation or
   environment; hence, among; in the company of.
prep. To denote a connection of friendship, support, alliance,
   assistance, countenance, etc.; hence, on the side of.
prep. To denote the accomplishment of cause, means, instrument,
   etc; -- sometimes equivalent to by.
prep. To denote association in thought, as for comparison or
   contrast.
prep. To denote simultaneous happening, or immediate succession
   or consequence.
prep. To denote having as a possession or an appendage; as, the
   firmament with its stars; a bride with a large fortune.','prep. 和...在一起, 以, 由于','','');
INSERT INTO entries VALUES('words','','n. the words that are spoken
n. language that is spoken or written','n. 言语；话语；字（word的复数）','','1:s3/0:word');
INSERT INTO entries VALUES('young','jʌŋ','n. any immature animal
n. United States film and television actress (1913-2000)
n. United States civil rights leader (1921-1971)
n. British physicist and Egyptologist; he revived the wave theory of light and proposed a three-component theory of color vision; he also played an important role in deciphering the hieroglyphics on the Rosetta Stone (1773-1829)','a. 年轻的, 无经验的, 朝气蓬勃的
n. 青年们, 幼小动物, 崽','','r:younger/t:youngest');
INSERT INTO pronunciations VALUES('a','[["AH0"], ["EY1"]]');
INSERT INTO pronunciations VALUES('adult','[["AH0", "D", "AH1", "L", "T"], ["AE1", "D", "AH0", "L", "T"]]');
INSERT INTO pronunciations VALUES('and','[["AH0", "N", "D"], ["AE1", "N", "D"]]');
INSERT INTO pronunciations VALUES('are','[["AA1", "R"], ["ER0"]]');
INSERT INTO pronunciations VALUES('babies','[["B", "EY1", "B", "IY0", "Z"]]');
INSERT INTO pronunciations VALUES('building','[["B", "IH1", "L", "D", "IH0", "NG"]]');
INSERT INTO pronunciations VALUES('carefully','[["K", "EH1", "R", "F", "AH0", "L", "IY0"]]');
INSERT INTO pronunciations VALUES('cat','[["K", "AE1", "T"]]');
INSERT INTO pronunciations VALUES('children','[["CH", "IH1", "L", "D", "R", "AH0", "N"]]');
INSERT INTO pronunciations VALUES('classical','[["K", "L", "AE1", "S", "IH0", "K", "AH0", "L"]]');
INSERT INTO pronunciations VALUES('clear','[["K", "L", "IH1", "R"]]');
INSERT INTO pronunciations VALUES('daily','[["D", "EY1", "L", "IY0"]]');
INSERT INTO pronunciations VALUES('developing','[["D", "IH0", "V", "EH1", "L", "AH0", "P", "IH0", "NG"]]');
INSERT INTO pronunciations VALUES('each','[["IY1", "CH"]]');
INSERT INTO pronunciations VALUES('early','[["ER1", "L", "IY0"]]');
INSERT INTO pronunciations VALUES('enjoy','[["EH2", "N", "JH", "OY1"], ["IH0", "N", "JH", "OY1"]]');
INSERT INTO pronunciations VALUES('family','[["F", "AE1", "M", "AH0", "L", "IY0"], ["F", "AE1", "M", "L", "IY0"]]');
INSERT INTO pronunciations VALUES('hello','[["HH", "AH0", "L", "OW1"], ["HH", "EH0", "L", "OW1"]]');
INSERT INTO pronunciations VALUES('i','[["AY1"]]');
INSERT INTO pronunciations VALUES('learn','[["L", "ER1", "N"]]');
INSERT INTO pronunciations VALUES('listen','[["L", "IH1", "S", "AH0", "N"]]');
INSERT INTO pronunciations VALUES('music','[["M", "Y", "UW1", "Z", "IH0", "K"]]');
INSERT INTO pronunciations VALUES('my','[["M", "AY1"]]');
INSERT INTO pronunciations VALUES('native','[["N", "EY1", "T", "IH0", "V"]]');
INSERT INTO pronunciations VALUES('natural','[["N", "AE1", "CH", "ER0", "AH0", "L"], ["N", "AE1", "CH", "R", "AH0", "L"]]');
INSERT INTO pronunciations VALUES('new','[["N", "UW1"], ["N", "Y", "UW1"]]');
INSERT INTO pronunciations VALUES('now','[["N", "AW1"]]');
INSERT INTO pronunciations VALUES('patient','[["P", "EY1", "SH", "AH0", "N", "T"]]');
INSERT INTO pronunciations VALUES('phrase','[["F", "R", "EY1", "Z"]]');
INSERT INTO pronunciations VALUES('practice','[["P", "R", "AE1", "K", "T", "AH0", "S"], ["P", "R", "AE1", "K", "T", "IH0", "S"]]');
INSERT INTO pronunciations VALUES('pregnant','[["P", "R", "EH1", "G", "N", "AH0", "N", "T"]]');
INSERT INTO pronunciations VALUES('record','[["R", "AH0", "K", "AO1", "R", "D"], ["R", "EH1", "K", "ER0", "D"], ["R", "IH0", "K", "AO1", "R", "D"]]');
INSERT INTO pronunciations VALUES('repeat','[["R", "IH0", "P", "IY1", "T"], ["R", "IY0", "P", "IY1", "T"]]');
INSERT INTO pronunciations VALUES('rhythm','[["R", "IH1", "DH", "AH0", "M"]]');
INSERT INTO pronunciations VALUES('short','[["SH", "AO1", "R", "T"]]');
INSERT INTO pronunciations VALUES('speech','[["S", "P", "IY1", "CH"]]');
INSERT INTO pronunciations VALUES('the','[["DH", "AH0"], ["DH", "AH1"], ["DH", "IY0"]]');
INSERT INTO pronunciations VALUES('then','[["DH", "EH1", "N"]]');
INSERT INTO pronunciations VALUES('they','[["DH", "EY1"]]');
INSERT INTO pronunciations VALUES('through','[["TH", "R", "UW1"]]');
INSERT INTO pronunciations VALUES('to','[["T", "UW1"], ["T", "IH0"], ["T", "AH0"]]');
INSERT INTO pronunciations VALUES('together','[["T", "AH0", "G", "EH1", "DH", "ER0"]]');
INSERT INTO pronunciations VALUES('we','[["W", "IY1"]]');
INSERT INTO pronunciations VALUES('with','[["W", "IH1", "DH"], ["W", "IH1", "TH"], ["W", "IH0", "TH"], ["W", "IH0", "DH"]]');
INSERT INTO pronunciations VALUES('words','[["W", "ER1", "D", "Z"]]');
INSERT INTO pronunciations VALUES('young','[["Y", "AH1", "NG"]]');
