const TAG_PATTERN = /#[^\s#，,。.!！?？;；:：、()（）[\]【】「」“”"'<>]+/g

export function splitTitleTags(title: string): { text: string; tags: string[] } {
  const matches = title.match(TAG_PATTERN) ?? []
  if (!matches.length) return { text: title, tags: [] }
  const tags = Array.from(new Set(matches))
  const text = title
    .replace(TAG_PATTERN, ' ')
    .replace(/\s+/g, ' ')
    .replace(/^[\s|｜·•,，、\-—]+|[\s|｜·•,，、\-—]+$/g, '')
    .trim()
  if (!text) return { text: title, tags: [] }
  return { text, tags }
}

export function TitleWithTags({ title, tagClassName = '' }: { title: string; tagClassName?: string }) {
  const { text, tags } = splitTitleTags(title)
  return <>
    <b>{text}</b>
    {tags.length > 0 && <span className={`title-tags ${tagClassName}`.trim()}>{tags.map((tag, index) => <span className="title-tag" key={tag + index}>{tag}</span>)}</span>}
  </>
}
