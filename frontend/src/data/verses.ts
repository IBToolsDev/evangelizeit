import { boot } from "./boot";
import { __ } from "./translate";

/**
 * The 30 verses of the daily prayer guide, each with its reference. The texts are the King James Version
 * and the World English Bible as eBible.org gives them (both public domain). Sites in the United Kingdom
 * read the WEB, as the boot says.
 */
export const VERSES: [string, string][] = boot.verse_translation === "WEB" ? getWeb() : getKjv();

/** The verse for a day, the same for every member: one of the 30, by the day of the year. */
export function getDayVerse(day: string): [string, string] {
	const days = Math.round(Date.parse(day) / 86_400_000);
	return VERSES[days % VERSES.length];
}

/** The thought that closes the day's prayers (1 Corinthians 3:6). */
export function getIncreaseVerse(): [string, string] {
	const text = boot.verse_translation === "WEB" ? __("I planted. Apollos watered. But God gave the increase.") : __("I have planted, Apollos watered; but God gave the increase.");
	return [text, __("1 Corinthians 3:6")];
}

function getKjv(): [string, string][] {
	return [
		[__("Who will have all men to be saved, and to come unto the knowledge of the truth."), __("1 Timothy 2:4")],
		[__("For the Son of man is come to seek and to save that which was lost."), __("Luke 19:10")],
		[__("No man can come to me, except the Father which hath sent me draw him: and I will raise him up at the last day."), __("John 6:44")],
		[__("Walk in wisdom toward them that are without, redeeming the time."), __("Colossians 4:5")],
		[__("The Lord is not slack concerning his promise, as some men count slackness; but is longsuffering to us-ward, not willing that any should perish, but that all should come to repentance."), __("2 Peter 3:9")],
		[__("For God, who commanded the light to shine out of darkness, hath shined in our hearts, to give the light of the knowledge of the glory of God in the face of Jesus Christ."), __("2 Corinthians 4:6")],
		[__("Brethren, my heart’s desire and prayer to God for Israel is, that they might be saved."), __("Romans 10:1")],
		[__("Withal praying also for us, that God would open unto us a door of utterance, to speak the mystery of Christ, for which I am also in bonds:"), __("Colossians 4:3")],
		[__("Pray ye therefore the Lord of the harvest, that he will send forth labourers into his harvest."), __("Matthew 9:38")],
		[__("I exhort therefore, that, first of all, supplications, prayers, intercessions, and giving of thanks, be made for all men;"), __("1 Timothy 2:1")],
		[__("And for me, that utterance may be given unto me, that I may open my mouth boldly, to make known the mystery of the gospel,"), __("Ephesians 6:19")],
		[__("But God commendeth his love toward us, in that, while we were yet sinners, Christ died for us."), __("Romans 5:8")],
		[__("Seek ye the LORD while he may be found, call ye upon him while he is near:"), __("Isaiah 55:6")],
		[__("For God so loved the world, that he gave his only begotten Son, that whosoever believeth in him should not perish, but have everlasting life."), __("John 3:16")],
		[__("For God sent not his Son into the world to condemn the world; but that the world through him might be saved."), __("John 3:17")],
		[__("A new heart also will I give you, and a new spirit will I put within you: and I will take away the stony heart out of your flesh, and I will give you an heart of flesh."), __("Ezekiel 36:26")],
		[__("And a certain woman named Lydia, a seller of purple, of the city of Thyatira, which worshipped God, heard us: whose heart the Lord opened, that she attended unto the things which were spoken of Paul."), __("Acts 16:14")],
		[__("Now then we are ambassadors for Christ, as though God did beseech you by us: we pray you in Christ’s stead, be ye reconciled to God."), __("2 Corinthians 5:20")],
		[__("And let us not be weary in well doing: for in due season we shall reap, if we faint not."), __("Galatians 6:9")],
		[__("He that goeth forth and weepeth, bearing precious seed, shall doubtless come again with rejoicing, bringing his sheaves with him."), __("Psalm 126:6")],
		[__("Confess your faults one to another, and pray one for another, that ye may be healed. The effectual fervent prayer of a righteous man availeth much."), __("James 5:16")],
		[__("But sanctify the Lord God in your hearts: and be ready always to give an answer to every man that asketh you a reason of the hope that is in you with meekness and fear:"), __("1 Peter 3:15")],
		[__("Let your light so shine before men, that they may see your good works, and glorify your Father which is in heaven."), __("Matthew 5:16")],
		[__("I say unto you, that likewise joy shall be in heaven over one sinner that repenteth, more than over ninety and nine just persons, which need no repentance."), __("Luke 15:7")],
		[__("For I am not ashamed of the gospel of Christ: for it is the power of God unto salvation to every one that believeth; to the Jew first, and also to the Greek."), __("Romans 1:16")],
		[__("Neither is there salvation in any other: for there is none other name under heaven given among men, whereby we must be saved."), __("Acts 4:12")],
		[__("Come unto me, all ye that labour and are heavy laden, and I will give you rest."), __("Matthew 11:28")],
		[__("And when he is come, he will reprove the world of sin, and of righteousness, and of judgment:"), __("John 16:8")],
		[__("So shall my word be that goeth forth out of my mouth: it shall not return unto me void, but it shall accomplish that which I please, and it shall prosper in the thing whereto I sent it."), __("Isaiah 55:11")],
		[__("Continue in prayer, and watch in the same with thanksgiving;"), __("Colossians 4:2")],
	];
}

function getWeb(): [string, string][] {
	return [
		[__("who desires all people to be saved and come to full knowledge of the truth."), __("1 Timothy 2:4")],
		[__("For the Son of Man came to seek and to save that which was lost."), __("Luke 19:10")],
		[__("No one can come to me unless the Father who sent me draws him; and I will raise him up in the last day."), __("John 6:44")],
		[__("Walk in wisdom toward those who are outside, redeeming the time."), __("Colossians 4:5")],
		[__("The Lord is not slow concerning his promise, as some count slowness; but he is patient with us, not wishing that anyone should perish, but that all should come to repentance."), __("2 Peter 3:9")],
		[__("seeing it is God who said, “Light will shine out of darkness,” who has shone in our hearts to give the light of the knowledge of the glory of God in the face of Jesus Christ."), __("2 Corinthians 4:6")],
		[__("Brothers, my heart’s desire and my prayer to God is for Israel, that they may be saved."), __("Romans 10:1")],
		[__("praying together for us also, that God may open to us a door for the word, to speak the mystery of Christ, for which I am also in bonds,"), __("Colossians 4:3")],
		[__("Pray therefore that the Lord of the harvest will send out laborers into his harvest."), __("Matthew 9:38")],
		[__("I exhort therefore, first of all, that petitions, prayers, intercessions, and givings of thanks be made for all men,"), __("1 Timothy 2:1")],
		[__("Pray for me, that utterance may be given to me in opening my mouth, to make known with boldness the mystery of the Good News,"), __("Ephesians 6:19")],
		[__("But God commends his own love toward us, in that while we were yet sinners, Christ died for us."), __("Romans 5:8")],
		[__("Seek Yahweh while he may be found. Call on him while he is near."), __("Isaiah 55:6")],
		[__("For God so loved the world, that he gave his only born Son, that whoever believes in him should not perish, but have eternal life."), __("John 3:16")],
		[__("For God didn’t send his Son into the world to judge the world, but that the world should be saved through him."), __("John 3:17")],
		[__("I will also give you a new heart, and I will put a new spirit within you. I will take away the stony heart out of your flesh, and I will give you a heart of flesh."), __("Ezekiel 36:26")],
		[__("A certain woman named Lydia, a seller of purple, of the city of Thyatira, one who worshiped God, heard us. The Lord opened her heart to listen to the things which were spoken by Paul."), __("Acts 16:14")],
		[__("We are therefore ambassadors on behalf of Christ, as though God were entreating by us: we beg you on behalf of Christ, be reconciled to God."), __("2 Corinthians 5:20")],
		[__("Let’s not be weary in doing good, for we will reap in due season if we don’t give up."), __("Galatians 6:9")],
		[__("He who goes out weeping, carrying seed for sowing, will certainly come again with joy, carrying his sheaves."), __("Psalm 126:6")],
		[__("Confess your sins to one another and pray for one another, that you may be healed. The insistent prayer of a righteous person is powerfully effective."), __("James 5:16")],
		[__("But sanctify the Lord God in your hearts. Always be ready to give an answer to everyone who asks you a reason concerning the hope that is in you, with humility and fear,"), __("1 Peter 3:15")],
		[__("Even so, let your light shine before men, that they may see your good works and glorify your Father who is in heaven."), __("Matthew 5:16")],
		[__("I tell you that even so there will be more joy in heaven over one sinner who repents, than over ninety-nine righteous people who need no repentance."), __("Luke 15:7")],
		[__("For I am not ashamed of the Good News of Christ, because it is the power of God for salvation for everyone who believes, for the Jew first, and also for the Greek."), __("Romans 1:16")],
		[__("There is salvation in no one else, for there is no other name under heaven that is given among men, by which we must be saved!"), __("Acts 4:12")],
		[__("Come to me, all you who labor and are heavily burdened, and I will give you rest."), __("Matthew 11:28")],
		[__("When he has come, he will convict the world about sin, about righteousness, and about judgment;"), __("John 16:8")],
		[__("so is my word that goes out of my mouth: it will not return to me void, but it will accomplish that which I please, and it will prosper in the thing I sent it to do."), __("Isaiah 55:11")],
		[__("Continue steadfastly in prayer, watching in it with thanksgiving,"), __("Colossians 4:2")],
	];
}
