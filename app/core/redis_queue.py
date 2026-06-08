import json

import redis.asyncio as redis
from typing import Optional

from app.core.config import settings
from app.core.logging import logger

QUEUE = 'pdf_processing_queue'

class RedisQueue:
    """ Redis job queue for PDF processing"""
    
    def __init__(self):
        self.redis_url = settings.redis_url
        self.queue_name = QUEUE
        self.redis_client: Optional[redis.Redis] = None

    async def connect(self):
        """ Connect to redis """
        try:
            self.redis_client = redis.from_url(
                self.redis_url,
                encoding='utf-8',
                decode_responses=True,
                socket_connect_timeout=10,
                socket_timeout=30,
                socket_keepalive=True
            )

            await self.redis_client.ping()
            logger.info("Redis connected : %s", self.redis_url)
        except Exception as e:
            logger.error("Redis connection failed: %s", e)
            raise

    async def disconnect(self):
        """Disconnect the redis """
        if self.redis_client:
            await self.redis_client.aclose()
            logger.info("Redis disconnected")

    async def enqueue_job(self, job_id:str, pdf_s3_url:str):
        """
        Push job to queue

        Return: job position in queue
        """
        try:
            job_data = {
                'run_id': job_id,
                'pdf_s3_url': pdf_s3_url,
            }
            assert self.redis_client is not None
            queue_length = await self.redis_client.rpush(
                self.queue_name,
                json.dumps(job_data)
            )

            logger.info("Job queued %s, queue length: %d", job_id, queue_length)
            return queue_length
        except Exception as e:
            logger.error("Failed to enqueue job: %s", e)
            raise

    async def get_next_job(self, timeout=0):
        """
        Get the next job from queue(blocking)
        Returns: (run_id, pdf_s3_url) or None if timeout
        """
        try:

            assert self.redis_client is not None
            result = await self.redis_client.blpop(
                self.queue_name,
                timeout=timeout
            )
            if result:
                _, job_json = result
                job_data = json.loads(job_json)

                run_id = job_data['run_id']
                pdf_s3_url = job_data['pdf_s3_url']

                logger.info("Got job from queue %s", run_id)
                return run_id, pdf_s3_url

            return None

        except redis.ConnectionError as e:
            logger.error("Redis connection error %s", e)
            raise
        except redis.TimeoutError as e:
            logger.warning("Redis read timed out while waiting for job: %s", e)
            return None
        except Exception as e:
            logger.error("Failed to get job %s", e)
            raise

    async def get_queue_length(self) -> int:
        """ Get current queue length """
        try:
            assert self.redis_client is not None
            length = await self.redis_client.llen(self.queue_name)
            return length
        except Exception as e:
            logger.error("Failed to get queue length: %s", e)
            raise

_queue = None

async def get_queue():
    """Get redis queue instance"""
    global _queue
    if _queue is None:
        _queue = RedisQueue()
        await _queue.connect()
    
    return _queue

async def close_queue():
    global _queue
    if _queue:
        await _queue.disconnect()
        _queue = None
