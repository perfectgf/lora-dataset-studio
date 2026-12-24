// What the button under a Gallery picture needs to know about it.

/** One of our own panoramas: its copy in the Gallery keeps the name the plugin gave it. */
export const isPanorama = img => /\/panorama_360_[0-9a-f]{32}\.png$/.test(img?.url || '')

/** What the page is told about the picture it starts from. */
export const photoOf = img => ({ url: img.url, name: img.url.split('/').pop() })

// The model reads about one megapixel of a photo. An upscaled picture can weigh 100 MB, too much to send.
const HEAVY = 10_000_000
const SIDE = 2560

async function lighter(data) {
  const picture = await createImageBitmap(data)
  const scale = Math.min(1, SIDE / Math.max(picture.width, picture.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(picture.width * scale)
  canvas.height = Math.round(picture.height * scale)
  const pen = canvas.getContext('2d')
  pen.imageSmoothingQuality = 'high'
  pen.drawImage(picture, 0, 0, canvas.width, canvas.height)
  picture.close()
  return new Promise((done, failed) => canvas.toBlob(blob => blob ? done(blob) : failed(new Error('No picture')), 'image/jpeg', 0.95))
}

/** That picture as a photo the form can show and send. */
export async function photoFile({ url, name }) {
  const answer = await fetch(url)
  if (!answer.ok) throw new Error('No picture')
  const found = await answer.blob()
  const data = found.size > HEAVY ? await lighter(found) : found
  return new File([data], name, { type: data.type })
}
