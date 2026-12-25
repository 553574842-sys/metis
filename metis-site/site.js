const locale = new URLSearchParams(window.location.search).get('lang') === 'en' ? 'en' : 'zh';
const language = document.querySelector('#language');
const languageTarget = new URL(window.location.href);
if (locale === 'en') {
  document.documentElement.lang = 'en';
  document.title = 'Metis · A personal library for learning from creators';
  document.querySelector('meta[name="description"]').content =
    'Turn Douyin videos, Xiaohongshu posts, and local material into knowledge you can search, cite, and reuse.';
  for (const element of document.querySelectorAll('[data-en]')) {
    element.textContent = element.dataset.en;
  }
  for (const element of document.querySelectorAll('[data-en-label]')) {
    element.setAttribute('aria-label', element.dataset.enLabel);
  }
  for (const image of document.querySelectorAll('[data-en-alt]')) {
    image.alt = image.dataset.enAlt;
  }
  for (const logo of document.querySelectorAll('.brand img')) {
    logo.alt = 'Metis';
  }
  document.querySelector('#readme').href = 'https://github.com/553574842-sys/metis/blob/main/README.en.md';
  language.textContent = '中文';
  language.lang = 'zh-CN';
  language.hreflang = 'zh-CN';
  language.setAttribute('aria-label', '查看简体中文版');
  languageTarget.searchParams.delete('lang');
} else {
  language.setAttribute('aria-label', 'Read in English');
  languageTarget.searchParams.set('lang', 'en');
}
language.href = languageTarget.href;

const sources = {
  clip: {
    locator: { zh: '00:42', en: '00:42' },
    zh: {
      title: '《第一次做用户访谈》',
      quote: '“可以从‘你上次遇到这个问题是什么时候’问起。请对方把当时做的事讲一遍，听完再问哪里最费劲。”',
      credit: '虚构创作者林川 · 视频转写',
    },
    en: {
      title: 'Your First User Interview',
      quote: '“Try asking, ‘When was the last time this happened?’ Ask them to walk you through what they did, then ask what took the most effort.”',
      credit: 'Lin Chuan, fictional creator · Video transcript',
    },
  },
  notes: {
    locator: { zh: '第 2 段', en: 'Para. 2' },
    zh: {
      title: '《怎么整理访谈记录》',
      quote: '“请对方讲一次实际经历。摘录一句原话，旁边记下当时的情境。你对这句话的理解放到另一栏。”',
      credit: '虚构创作者周宁 · 图文正文',
    },
    en: {
      title: 'How to Organize Interview Notes',
      quote: '“Ask the person to describe a real experience. Copy one quote and write the context beside it. Put your interpretation in a separate column.”',
      credit: 'Zhou Ning, fictional creator · Post excerpt',
    },
  },
};

const examples = {
  opening: {
    zh: {
      title: '先追问实例，再归纳观点',
      text: '请对方回忆上一次遇到问题的情境。先听清他们做了什么，再问哪个环节最费劲。',
    },
    en: {
      title: 'Ask for a specific example first',
      text: 'Ask the person to recall the last time the problem happened. Let them explain what they did, then ask which part took the most effort.',
    },
    sources: [sources.clip],
  },
  notes: {
    zh: {
      title: '分开记录原话、情境和解读',
      text: '从实际经历里摘录一句原话，旁边写下它出现的情境。把自己的理解另记一栏，复盘时可以回到原话核对。',
    },
    en: {
      title: 'Give quotes, context, and interpretation their own space',
      text: 'Copy a quote from a real experience and record the situation beside it. Write your interpretation separately so you can check it against their words later.',
    },
    sources: [sources.notes],
  },
  compare: {
    zh: {
      title: '两位作者都从一次实际经历入手',
      text: '林川用「上一次」打开访谈。周宁建议先请对方讲具体经历，再记录原话与情境。两种做法都能把讨论落到发生过的事上。',
    },
    en: {
      title: 'Both creators start with a real experience',
      text: 'Lin starts the interview by asking about the last time something happened. Zhou asks for a real experience and records the quote alongside its context. Both ground the discussion in something that happened.',
    },
    sources: [sources.clip, sources.notes],
  },
};

const buttons = [...document.querySelectorAll('[data-question]')];
const questionText = document.querySelector('#answer-question');
const answerTitle = document.querySelector('#answer-title');
const answerText = document.querySelector('#answer-text');
const citations = document.querySelector('#citations');

function citationElement(source) {
  const content = source[locale];
  const citation = document.createElement('details');
  citation.className = 'citation';

  const summary = document.createElement('summary');
  const locator = document.createElement('span');
  locator.className = 'cite-time';
  locator.textContent = source.locator[locale];
  const title = document.createElement('span');
  title.textContent = content.title;
  summary.append(locator, title);

  const quote = document.createElement('blockquote');
  quote.textContent = content.quote;
  const credit = document.createElement('p');
  credit.textContent = content.credit;
  citation.append(summary, quote, credit);
  return citation;
}

function showExample(button) {
  const example = examples[button.dataset.question];
  for (const option of buttons) {
    option.setAttribute('aria-pressed', String(option === button));
  }
  questionText.textContent = button.textContent;
  answerTitle.textContent = example[locale].title;
  answerText.textContent = example[locale].text;
  citations.replaceChildren(...example.sources.map(citationElement));
}

for (const button of buttons) {
  button.addEventListener('click', () => {
    if (button.getAttribute('aria-pressed') !== 'true') showExample(button);
  });
}
if (locale === 'en') showExample(buttons[0]);
document.querySelector('.questions').hidden = false;

window.addEventListener('hashchange', () => {
  languageTarget.hash = window.location.hash;
  language.href = languageTarget.href;
});
