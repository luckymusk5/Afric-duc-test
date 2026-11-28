import QRCode from 'qrcode';

export function QrSvg({ value, size = 240 }) {
  const modules = QRCode.create(value, { errorCorrectionLevel: 'M' }).modules;
  const quiet = 4;
  const dimension = modules.size + quiet * 2;
  const path = [];

  for (let y = 0; y < modules.size; y++) {
    for (let x = 0; x < modules.size; x++) {
      if (modules.get(y, x)) path.push(`M${x + quiet},${y + quiet}h1v1h-1z`);
    }
  }

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox={`0 0 ${dimension} ${dimension}`}
      width={size}
      height={size}
      shapeRendering="crispEdges"
      role="img"
      aria-label="QR code"
    >
      <rect width="100%" height="100%" fill="#fff" />
      <path d={path.join('')} fill="#000" />
    </svg>
  );
}
