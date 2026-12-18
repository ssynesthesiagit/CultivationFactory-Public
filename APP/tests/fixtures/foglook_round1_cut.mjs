// Negative control: the presentation filter shipped in b0915c5c, adapted only
// to the helper signature. Keep this small fixture independent of Git history.
export function softFogCut(mask, cell, owner, remembered = false) {
  const soft = owner.softCutCanvas ||= document.createElement('canvas');
  if (soft.width !== mask.width || soft.height !== mask.height) {
    soft.width = mask.width; soft.height = mask.height;
  }
  const c = soft.getContext('2d');
  c.globalCompositeOperation = 'source-over';
  c.clearRect(0, 0, soft.width, soft.height);
  c.filter = `blur(${remembered ? cell / 8 : cell / 4}px)`;
  c.drawImage(mask, 0, 0);
  c.filter = 'none';
  c.globalCompositeOperation = 'destination-in';
  for (let i = 0; i < 3; i++) c.drawImage(soft, 0, 0);
  c.drawImage(mask, 0, 0);
  c.globalCompositeOperation = 'source-over';
  return soft;
}
