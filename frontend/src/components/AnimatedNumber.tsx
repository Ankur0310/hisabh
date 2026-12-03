import React, { useEffect, useRef, useState } from 'react';
import { animate } from 'motion/react';
import { formatINR } from '../utils/format';

interface AnimatedINRProps {
  value: number;
  decimals?: number;
  showPlus?: boolean;
  className?: string;
}

export const AnimatedINR: React.FC<AnimatedINRProps> = ({
  value,
  decimals = 0,
  showPlus = false,
  className = '',
}) => {
  const [displayValue, setDisplayValue] = useState(value);
  const prevValue = useRef(value);

  useEffect(() => {
    const start = prevValue.current;
    if (start === value) return;
    const controls = animate(start, value, {
      duration: 0.42,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (latest) => {
        setDisplayValue(decimals > 0 ? Number(latest.toFixed(decimals)) : Math.round(latest));
      },
    });
    prevValue.current = value;
    return () => controls.stop();
  }, [value, decimals]);

  return (
    <span className={`tabular-nums ${className}`}>
      {formatINR(displayValue, { decimals, showPlus })}
    </span>
  );
};
